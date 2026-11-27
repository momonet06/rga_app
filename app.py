import os, json, secrets, shutil, threading, time, datetime as dt
from functools import wraps
from flask import Flask, request, jsonify, session, send_file, send_from_directory, abort
from openpyxl import load_workbook
from werkzeug.security import check_password_hash, generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
def load_env(path):
    """Charge un fichier .env (CLE=valeur). Les variables d'environnement deja definies restent prioritaires."""
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8-sig"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))

load_env(os.path.join(BASE, ".env"))
SEED = os.path.join(BASE, "suivi_rga.xlsx")
S3_BUCKET = os.environ.get("S3_BUCKET")          # defini sur Heroku : le fichier vit dans S3
S3_KEY = os.environ.get("S3_KEY", "suivi_rga.xlsx")
XLSX = "/tmp/suivi_rga.xlsx" if S3_BUCKET else os.environ.get("XLSX_PATH", SEED)
USERS_PATH = "/tmp/users.json" if S3_BUCKET else os.environ.get("USERS_PATH", os.path.join(BASE, "users.json"))
PWD_HASH = generate_password_hash(os.environ.get("APP_PASSWORD", "changeme"))
app = Flask(__name__, static_folder="static")
ON_HEROKU = bool(os.environ.get("DYNO") or os.environ.get("BEHIND_PROXY"))  # Heroku, Back4app, etc.
if ON_HEROKU:
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

if S3_BUCKET:
    import boto3
    from botocore.exceptions import ClientError
    _s3 = boto3.client("s3")
    try:
        _s3.download_file(S3_BUCKET, S3_KEY, XLSX)
    except ClientError:                              # premier demarrage : on envoie le fichier fourni
        shutil.copy(SEED, XLSX)
        _s3.upload_file(XLSX, S3_BUCKET, S3_KEY)
    try:
        _s3.download_file(S3_BUCKET, "users.json", USERS_PATH)
    except ClientError:
        pass
if not S3_BUCKET and not os.path.exists(XLSX):       # disque persistant vide (Render, etc.) : on y copie le fichier fourni
    os.makedirs(os.path.dirname(XLSX), exist_ok=True)
    shutil.copy(SEED, XLSX)
app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(32)
app.config.update(SESSION_COOKIE_SECURE=ON_HEROKU, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=dt.timedelta(hours=8))
LOCK = threading.Lock()
FAILS = {}  # ip -> (nb échecs, verrouillé jusqu’à)
SHEETS = {
    "suivi": dict(cols=["date_jour", "Delegation", "ZDA", "Interviewer", "nbre_Entretien"], table="Tableau7", min_ref=2),
    "affectation": dict(cols=["Jour", "Delegation", "Secteur", "ZDA", "Supervisor"], table="Affectation", min_ref=1363),
}

ADMIN_LOGIN = os.environ.get("ADMIN_LOGIN", "admin").strip().lower()
DUMMY = generate_password_hash("x")

def load_users():
    try:
        with open(USERS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}

def save_users(u):
    tmp = USERS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(u, f)
    os.replace(tmp, USERS_PATH)
    if S3_BUCKET:
        _s3.upload_file(USERS_PATH, S3_BUCKET, "users.json")

def auth(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("ok") or (session.get("role") == "superviseur" and session.get("sup") not in load_users()):
            session.clear()
            return jsonify(error="Non authentifié"), 401
        return f(*a, **k)
    return w

def admin(f):
    @auth
    @wraps(f)
    def w(*a, **k):
        if session.get("role") != "admin":
            return jsonify(error="Réservé à l’administrateur"), 403
        return f(*a, **k)
    return w

def mine():
    """Nom du superviseur connecté (None pour l'administrateur)."""
    return session["name"] if session.get("role") == "superviseur" else None

def guard(name, rid=None):
    if session.get("role") == "admin":
        return
    if name != "suivi":
        abort(403)
    if rid is not None:
        zs = {r["ZDA"] for r in read_rows("affectation") if r["Supervisor"] == session["name"]}
        row = next((r for r in read_rows("suivi") if r["id"] == rid), None)
        if not row or row["ZDA"] not in zs:
            abort(403)

@app.post("/api/login")
def login():
    ip = request.remote_addr
    n, until = FAILS.get(ip, (0, 0))
    if until > time.time():
        return jsonify(error="Trop de tentatives, réessayez dans quelques minutes."), 429
    d = request.json or {}
    ident, pw = str(d.get("login", "")).strip(), str(d.get("password", ""))
    ok, role, name, sup = False, None, None, None
    if ident.lower() == ADMIN_LOGIN:
        ok = check_password_hash(PWD_HASH, pw)
        role, name = "admin", "Administrateur"
    else:
        s = {x["code"].lower(): x for x in read_ref()["supervisors"]}.get(ident.lower())
        u = load_users().get(s["code"]) if s else None
        ok = check_password_hash(u["hash"] if u else DUMMY, pw) and bool(u)
        if ok:
            role, name, sup = "superviseur", s["nom"], s["code"]
    if ok:
        FAILS.pop(ip, None)
        session.clear(); session.permanent = True
        session.update(ok=True, role=role, name=name, sup=sup)
        return jsonify(ok=True, role=role, name=name)
    n += 1
    FAILS[ip] = (n, time.time() + 300 if n >= 5 else 0)
    time.sleep(1)
    return jsonify(error="Identifiant ou mot de passe incorrect"), 401

@app.post("/api/logout")
def logout():
    session.clear(); return jsonify(ok=True)

@app.get("/api/session")
def sess():
    return jsonify(ok=bool(session.get("ok")), role=session.get("role"), name=session.get("name"))

def iso(v):
    return v.date().isoformat() if isinstance(v, dt.datetime) else v.isoformat() if isinstance(v, dt.date) else v

def read_rows(name):
    cols = SHEETS[name]["cols"]
    wb = load_workbook(XLSX, read_only=True, data_only=True)
    out = []
    for i, r in enumerate(wb[name].iter_rows(min_row=2, max_col=5, values_only=True), start=2):
        if any(v not in (None, "") for v in r):
            out.append({"id": i, **{c: iso(v) for c, v in zip(cols, r)}})
    wb.close()
    return out

def read_ref():
    wb = load_workbook(XLSX, read_only=True, data_only=True)
    rows = list(wb["db"].iter_rows(min_row=2, max_row=400, values_only=True))
    wb.close()
    def pick(keys, idx):
        return [dict(zip(keys, [r[i] for i in idx])) for r in rows if r[idx[0]] is not None]
    return dict(
        supervisors=pick(["code", "nom", "email", "gsm"], [0, 1, 2, 3]),
        interviewers=pick(["code_s", "code", "nom"], [5, 6, 7]),
        sectors=pick(["deleg", "code", "nom"], [9, 10, 11]),
        delegations=pick(["code", "nom"], [13, 14]),
        zda=pick(["sect", "code", "expl"], [16, 17, 18]))

@app.get("/api/data")
@auth
def data():
    ref, aff, suivi = read_ref(), read_rows("affectation"), read_rows("suivi")
    if session.get("role") == "superviseur":      # le superviseur ne voit que son périmètre
        nom, code = session["name"], session["sup"]
        aff = [x for x in aff if x["Supervisor"] == nom]
        z = {x["ZDA"] for x in aff}
        suivi = [x for x in suivi if x["ZDA"] in z]
        ref["zda"] = [x for x in ref["zda"] if x["code"] in z]
        sc = {x["sect"] for x in ref["zda"]}
        ref["sectors"] = [x for x in ref["sectors"] if x["code"] in sc]
        dl = {x["deleg"] for x in ref["sectors"]}
        ref["delegations"] = [x for x in ref["delegations"] if x["code"] in dl]
        ref["supervisors"] = [x for x in ref["supervisors"] if x["code"] == code]
        ref["interviewers"] = [x for x in ref["interviewers"] if x["code_s"] == code]
    return jsonify(ref=ref, suivi=suivi, affectation=aff)

def clean(name, d):
    cols = SHEETS[name]["cols"]
    try:
        vals = [dt.date.fromisoformat(str(d[cols[0]])[:10])]
        vals += [str(d[cols[1]]).strip()]
        if name == "suivi":
            vals += [int(d["ZDA"]), str(d["Interviewer"]).strip(), int(d["nbre_Entretien"])]
            if vals[4] < 0: raise ValueError
        else:
            vals += [str(d["Secteur"]).strip(), int(d["ZDA"]), str(d["Supervisor"]).strip()]
    except (KeyError, ValueError, TypeError):
        raise ValueError("Champs invalides ou manquants")
    if any(v in ("", None) for v in vals):
        raise ValueError("Tous les champs sont obligatoires")
    return vals

def check_suivi(v, only=None):
    sups = {r["Supervisor"] for r in read_rows("affectation") if r["ZDA"] == v[2]}
    if only:
        sups &= {only}
    if not sups:
        raise ValueError("Cette ZDA ne figure pas dans la liste de vos affectations" if only else "Cette ZDA ne figure pas dans la liste des affectations")
    ref = read_ref()
    codes = {s["code"] for s in ref["supervisors"] if s["nom"] in sups}
    if v[3] not in {i["nom"] for i in ref["interviewers"] if i["code_s"] in codes}:
        raise ValueError("Cet enquêteur n’appartient pas au superviseur affecté à cette ZDA")

def write(ws, row, vals):
    for j, v in enumerate(vals, start=1):
        c = ws.cell(row, j); c.value = v
        if j == 1: c.number_format = "dd/mm/yyyy"

def mutate(name, fn):
    cfg = SHEETS[name]
    with LOCK:
        wb = load_workbook(XLSX)
        ws = wb[name]
        res = fn(ws)
        used = [r for r in range(2, ws.max_row + 1) if any(ws.cell(r, c).value not in (None, "") for c in range(1, 6))]
        ref = f"A1:E{max(max(used or [1]), cfg['min_ref'])}"
        t = ws.tables[cfg["table"]]; t.ref = ref
        if t.autoFilter is not None: t.autoFilter.ref = ref
        shutil.copy2(XLSX, XLSX + ".bak")
        tmp = XLSX + ".tmp"; wb.save(tmp); os.replace(tmp, XLSX)
        if S3_BUCKET:
            _s3.upload_file(XLSX, S3_BUCKET, S3_KEY)
        return res

def empty_row(ws):
    r = 2
    while any(ws.cell(r, c).value not in (None, "") for c in range(1, 6)):
        r += 1
    return r

@app.post("/api/<name>")
@auth
def add(name):
    if name not in SHEETS: return jsonify(error="Inconnu"), 404
    guard(name)
    vals = clean(name, request.json or {})
    if name == "suivi": check_suivi(vals, mine())
    def f(ws):
        r = empty_row(ws); write(ws, r, vals); return r
    return jsonify(ok=True, id=mutate(name, f))

@app.put("/api/<name>/<int:rid>")
@auth
def edit(name, rid):
    if name not in SHEETS or rid < 2: return jsonify(error="Inconnu"), 404
    guard(name, rid)
    vals = clean(name, request.json or {})
    if name == "suivi": check_suivi(vals, mine())
    mutate(name, lambda ws: write(ws, rid, vals))
    return jsonify(ok=True)

@app.delete("/api/<name>/<int:rid>")
@auth
def delete(name, rid):
    if name not in SHEETS or rid < 2: return jsonify(error="Inconnu"), 404
    guard(name, rid)
    def f(ws):
        for c in range(1, 6): ws.cell(rid, c).value = None
    mutate(name, f)
    return jsonify(ok=True)

@app.get("/api/export")
@admin
def export():
    return send_file(XLSX, as_attachment=True, download_name="suivi_rga.xlsx")

@app.post("/api/profile/password")
@auth
def change_pwd():
    if session.get("role") != "superviseur":
        return jsonify(error="Le mot de passe administrateur se modifie dans le fichier .env"), 400
    d = request.json or {}
    cur, new = str(d.get("current", "")), str(d.get("new", ""))
    code = session["sup"]; key = "pw:" + code
    n, until = FAILS.get(key, (0, 0))
    if until > time.time():
        return jsonify(error="Trop de tentatives, réessayez dans quelques minutes."), 429
    err = None
    with LOCK:
        u = load_users()
        if not check_password_hash(u[code]["hash"], cur):
            n += 1; FAILS[key] = (n, time.time() + 300 if n >= 5 else 0)
            err = "Mot de passe actuel incorrect"
        elif len(new) < 8:
            err = "Le nouveau mot de passe doit contenir au moins 8 caractères"
        elif new == cur or new.lower() == code.lower():
            err = "Choisissez un mot de passe différent de l’actuel et de votre identifiant"
        else:
            u[code]["hash"] = generate_password_hash(new); save_users(u)
    if err:
        time.sleep(1)
        return jsonify(error=err), 400
    FAILS.pop(key, None)
    return jsonify(ok=True)

@app.get("/api/users")
@admin
def users_list():
    u = load_users()
    return jsonify([{"code": s["code"], "nom": s["nom"], "actif": s["code"] in u} for s in read_ref()["supervisors"]])

@app.post("/api/users/<code>/password")
@admin
def users_pwd(code):
    if code not in {s["code"] for s in read_ref()["supervisors"]}:
        return jsonify(error="Superviseur inconnu"), 404
    pw = str((request.json or {}).get("password") or "").strip()
    if pw and len(pw) < 8:
        raise ValueError("8 caractères minimum")
    pw = pw or secrets.token_urlsafe(8)
    with LOCK:
        u = load_users(); u[code] = {"hash": generate_password_hash(pw)}; save_users(u)
    return jsonify(ok=True, password=pw)

@app.delete("/api/users/<code>")
@admin
def users_del(code):
    with LOCK:
        u = load_users(); u.pop(code, None); save_users(u)
    return jsonify(ok=True)

@app.errorhandler(403)
def forbid(e): return jsonify(error="Accès refusé"), 403

@app.errorhandler(ValueError)
def bad(e): return jsonify(error=str(e)), 400

@app.errorhandler(PermissionError)
def locked(e): return jsonify(error="Fichier verrouillé : fermez-le dans Excel puis réessayez."), 423

@app.before_request
def force_https():
    if ON_HEROKU and request.headers.get("X-Forwarded-Proto") == "http":
        from flask import redirect
        return redirect(request.url.replace("http://", "https://", 1), 301)

@app.after_request
def nocache(r):
    r.headers["Cache-Control"] = "public, max-age=86400" if request.path.startswith("/static/assets/") else "no-store"
    return r

@app.get("/")
def index(): return send_from_directory("static", "index.html")

if __name__ == "__main__":
    if os.environ.get("APP_PASSWORD", "changeme") == "changeme":
        print("ATTENTION: mot de passe par defaut (changeme). Definissez APP_PASSWORD.")
    app.run(host=os.environ.get("HOST", "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"), port=int(os.environ.get("PORT", 5000)))
