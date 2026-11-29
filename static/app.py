import os, io, secrets, time, datetime as dt
from urllib.parse import urlparse
from functools import wraps
from flask import Flask, request, jsonify, session, send_file, send_from_directory, abort, Response, redirect
from pymongo import MongoClient, ASCENDING
from pymongo.collation import Collation
from pymongo.errors import PyMongoError
from bson import ObjectId
from bson.errors import InvalidId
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
# Production = derriere un proxy HTTPS (Heroku, Render, Back4app...). Render definit RENDER=true.
ON_HEROKU = bool(os.environ.get("DYNO") or os.environ.get("BEHIND_PROXY") or os.environ.get("RENDER"))
_pw = os.environ.get("APP_PASSWORD", "")
if ON_HEROKU:   # refuse de demarrer en production avec une configuration faible
    if _pw in ("", "changeme") or len(_pw) < 12:
        raise RuntimeError("APP_PASSWORD doit etre defini (12 caracteres minimum) en production.")
    if len(os.environ.get("SECRET_KEY", "")) < 32:
        raise RuntimeError("SECRET_KEY doit etre defini (32 caracteres minimum) en production.")
PWD_HASH = generate_password_hash(_pw or "changeme")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "https://rga-app.onrender.com").rstrip("/")
app = Flask(__name__, static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024   # corps de requete limite a 64 Ko
if ON_HEROKU:
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

# ---------- MongoDB ----------
client = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017"), serverSelectionTimeoutMS=5000)
db = client[os.environ.get("MONGO_DB", "rga")]
CI = Collation(locale="en", strength=2)  # comparaison insensible a la casse

def ensure_indexes():
    db.users.create_index("code", unique=True)
    db.supervisors.create_index("code", unique=True)
    db.suivi.create_index("ZDA")
    db.affectation.create_index("ZDA")
    db.affectation.create_index("Supervisor")
    db.interviewers.create_index("code_s")

app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(32)   # en production : obligatoire (verifie plus haut)
app.config.update(SESSION_COOKIE_SECURE=ON_HEROKU, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=dt.timedelta(hours=8))
FAILS = {}  # ip -> (nb échecs, verrouillé jusqu’à)  (par processus : voir rapport pour Redis/Flask-Limiter)

def prune_fails():
    """Borne la memoire : supprime les verrous expires quand le dictionnaire grossit."""
    if len(FAILS) > 5000:
        now = time.time()
        for k in [k for k, (_, u) in FAILS.items() if u < now]:
            FAILS.pop(k, None)

def body():
    """Corps JSON garanti etre un objet (evite les 500 si on envoie une liste ou du texte)."""
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}
SHEETS = {   # nom de collection -> colonnes (meme ordre que l'ancien Excel)
    "suivi": dict(cols=["date_jour", "Delegation", "ZDA", "Interviewer", "nbre_Entretien"]),
    "affectation": dict(cols=["Jour", "Delegation", "Secteur", "ZDA", "Supervisor"]),
}

ADMIN_LOGIN = os.environ.get("ADMIN_LOGIN", "admin").strip().lower()
DUMMY = generate_password_hash("x")

def get_user(code):
    return db.users.find_one({"code": code})

def set_user_hash(code, h):
    db.users.update_one({"code": code}, {"$set": {"hash": h}}, upsert=True)

def auth(f):
    @wraps(f)
    def w(*a, **k):
        u = get_user(session.get("sup")) if session.get("role") == "superviseur" else None
        if not session.get("ok") or (session.get("role") == "superviseur" and (not u or session.get("pv") != u["hash"][-16:])):
            session.clear()   # compte desactive ou mot de passe change/reinitialise : session invalidee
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

def to_oid(rid):
    try:
        return ObjectId(rid)
    except (InvalidId, TypeError):
        abort(404)

def guard(name, rid=None):
    if session.get("role") == "admin":
        return
    if name != "suivi":
        abort(403)
    if rid is not None:
        row = db.suivi.find_one({"_id": rid}, {"ZDA": 1})
        if not row or not db.affectation.count_documents({"Supervisor": session["name"], "ZDA": row["ZDA"]}, limit=1):
            abort(403)

@app.post("/api/login")
def login():
    ip = request.remote_addr
    prune_fails()
    n, until = FAILS.get(ip, (0, 0))
    if until > time.time():
        return jsonify(error="Trop de tentatives, réessayez dans quelques minutes."), 429
    d = body()
    ident, pw = str(d.get("login", "")).strip()[:64], str(d.get("password", ""))[:256]
    ok, role, name, sup, pv = False, None, None, None, None
    if ident.lower() == ADMIN_LOGIN:
        ok = check_password_hash(PWD_HASH, pw)
        role, name = "admin", "Administrateur"
    else:
        s = db.supervisors.find_one({"code": ident}, collation=CI) if ident else None
        u = get_user(s["code"]) if s else None
        ok = check_password_hash(u["hash"] if u else DUMMY, pw) and bool(u)
        if ok:
            role, name, sup, pv = "superviseur", s["nom"], s["code"], u["hash"][-16:]
    if ok:
        FAILS.pop(ip, None)
        session.clear(); session.permanent = True
        session.update(ok=True, role=role, name=name, sup=sup, pv=pv)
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

def read_rows(name, query=None):
    cols = SHEETS[name]["cols"]
    return [{"id": str(d["_id"]), **{c: iso(d.get(c)) for c in cols}}
            for d in db[name].find(query or {}).sort("_id", ASCENDING)]

def coll(name, keys, query=None):
    return [{k: d.get(k) for k in keys} for d in db[name].find(query or {}).sort("_id", ASCENDING)]

def read_ref():
    return dict(
        supervisors=coll("supervisors", ["code", "nom", "email", "gsm"]),
        interviewers=coll("interviewers", ["code_s", "code", "nom"]),
        sectors=coll("sectors", ["deleg", "code", "nom"]),
        delegations=coll("delegations", ["code", "nom"]),
        zda=coll("zda", ["sect", "code", "expl"]))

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
            if not 0 <= vals[4] <= 10000: raise ValueError
        else:
            vals += [str(d["Secteur"]).strip(), int(d["ZDA"]), str(d["Supervisor"]).strip()]
        if not 0 <= vals[3 if name == "affectation" else 2] <= 10**9: raise ValueError
    except (KeyError, ValueError, TypeError, OverflowError):
        raise ValueError("Champs invalides ou manquants")
    if any(v in ("", None) for v in vals):
        raise ValueError("Tous les champs sont obligatoires")
    if any(isinstance(v, str) and len(v) > 100 for v in vals):
        raise ValueError("Valeur trop longue")
    # la delegation doit exister dans le referentiel (empeche l'injection de HTML / formules Excel)
    if not db.delegations.count_documents({"nom": vals[1]}, limit=1):
        raise ValueError("Délégation inconnue")
    return vals

def check_suivi(v, only=None):
    sups = set(db.affectation.distinct("Supervisor", {"ZDA": v[2]}))
    if only:
        sups &= {only}
    if not sups:
        raise ValueError("Cette ZDA ne figure pas dans la liste de vos affectations" if only else "Cette ZDA ne figure pas dans la liste des affectations")
    codes = [x["code"] for x in db.supervisors.find({"nom": {"$in": list(sups)}}, {"code": 1})]
    if not db.interviewers.count_documents({"code_s": {"$in": codes}, "nom": v[3]}, limit=1):
        raise ValueError("Cet enquêteur n’appartient pas au superviseur affecté à cette ZDA")

def to_doc(name, vals):
    doc = dict(zip(SHEETS[name]["cols"], vals))
    d = doc[SHEETS[name]["cols"][0]]
    doc[SHEETS[name]["cols"][0]] = dt.datetime(d.year, d.month, d.day)   # date BSON (minuit UTC)
    return doc

@app.post("/api/<name>")
@auth
def add(name):
    if name not in SHEETS: return jsonify(error="Inconnu"), 404
    guard(name)
    vals = clean(name, body())
    if name == "suivi": check_suivi(vals, mine())
    res = db[name].insert_one(to_doc(name, vals))
    return jsonify(ok=True, id=str(res.inserted_id))

@app.put("/api/<name>/<rid>")
@auth
def edit(name, rid):
    if name not in SHEETS: return jsonify(error="Inconnu"), 404
    oid = to_oid(rid)
    guard(name, oid)
    vals = clean(name, body())
    if name == "suivi": check_suivi(vals, mine())
    if not db[name].update_one({"_id": oid}, {"$set": to_doc(name, vals)}).matched_count:
        return jsonify(error="Inconnu"), 404
    return jsonify(ok=True)

@app.delete("/api/<name>/<rid>")
@auth
def delete(name, rid):
    if name not in SHEETS: return jsonify(error="Inconnu"), 404
    oid = to_oid(rid)
    guard(name, oid)
    db[name].delete_one({"_id": oid})
    return jsonify(ok=True)

@app.get("/api/export")
@admin
def export():
    """Genere un classeur Excel a la volee a partir de MongoDB (sauvegarde lisible)."""
    from openpyxl import Workbook
    wb = Workbook(); wb.remove(wb.active)
    for name, cfg in SHEETS.items():
        ws = wb.create_sheet(name); ws.append(cfg["cols"])
        for r in db[name].find().sort("_id", ASCENDING):
            row = [r.get(c) for c in cfg["cols"]]
            ws.append(row); ws.cell(ws.max_row, 1).number_format = "dd/mm/yyyy"
            for c in ws[ws.max_row]:
                if c.data_type == "f": c.data_type = "s"   # une valeur commencant par "=" reste du texte (anti formula-injection)
    ref = read_ref()
    for name, rows in ref.items():
        ws = wb.create_sheet("ref_" + name)
        if rows:
            ws.append(list(rows[0].keys()))
            for r in rows:
                ws.append(list(r.values()))
                for c in ws[ws.max_row]:
                    if c.data_type == "f": c.data_type = "s"
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="suivi_rga.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

@app.post("/api/profile/password")
@auth
def change_pwd():
    if session.get("role") != "superviseur":
        return jsonify(error="Le mot de passe administrateur se modifie dans le fichier .env"), 400
    d = body()
    cur, new = str(d.get("current", ""))[:256], str(d.get("new", ""))[:256]
    code = session["sup"]; key = "pw:" + code
    n, until = FAILS.get(key, (0, 0))
    if until > time.time():
        return jsonify(error="Trop de tentatives, réessayez dans quelques minutes."), 429
    err = None
    u = get_user(code)
    if not u or not check_password_hash(u["hash"], cur):
        n += 1; FAILS[key] = (n, time.time() + 300 if n >= 5 else 0)
        err = "Mot de passe actuel incorrect"
    elif len(new) < 8:
        err = "Le nouveau mot de passe doit contenir au moins 8 caractères"
    elif new == cur or new.lower() == code.lower():
        err = "Choisissez un mot de passe différent de l’actuel et de votre identifiant"
    else:
        h = generate_password_hash(new)
        set_user_hash(code, h)
        session["pv"] = h[-16:]   # la session courante reste valide, les autres sont invalidees
    if err:
        time.sleep(1)
        return jsonify(error=err), 400
    FAILS.pop(key, None)
    return jsonify(ok=True)

@app.get("/api/users")
@admin
def users_list():
    actifs = {u["code"] for u in db.users.find({}, {"code": 1})}
    return jsonify([{"code": s["code"], "nom": s["nom"], "actif": s["code"] in actifs}
                    for s in db.supervisors.find().sort("_id", ASCENDING)])

@app.post("/api/users/<code>/password")
@admin
def users_pwd(code):
    if not db.supervisors.count_documents({"code": code}, limit=1):
        return jsonify(error="Superviseur inconnu"), 404
    pw = str(body().get("password") or "").strip()[:256]
    if pw and len(pw) < 8:
        raise ValueError("8 caractères minimum")
    pw = pw or secrets.token_urlsafe(8)
    set_user_hash(code, generate_password_hash(pw))
    return jsonify(ok=True, password=pw)

@app.delete("/api/users/<code>")
@admin
def users_del(code):
    db.users.delete_one({"code": code})
    return jsonify(ok=True)

@app.errorhandler(403)
def forbid(e): return jsonify(error="Accès refusé"), 403

@app.errorhandler(ValueError)
def bad(e): return jsonify(error=str(e)), 400

@app.errorhandler(413)
def toolarge(e): return jsonify(error="Requête trop volumineuse"), 413

@app.errorhandler(500)
def srverr(e):
    app.logger.exception("Erreur interne")
    return jsonify(error="Erreur interne du serveur"), 500

@app.errorhandler(PyMongoError)
def dberr(e):
    app.logger.exception("Erreur MongoDB")
    return jsonify(error="Base de données indisponible, réessayez dans un instant."), 503

@app.before_request
def force_https():
    if ON_HEROKU and request.headers.get("X-Forwarded-Proto") == "http":
        return redirect(request.url.replace("http://", "https://", 1), 301)

@app.before_request
def same_origin():
    """Defense CSRF en profondeur (en plus de SameSite=Lax) : refuse les ecritures venant d'une autre origine."""
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        o = request.headers.get("Origin")
        if o and urlparse(o).netloc != request.host:
            abort(403)

CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; "
       "form-action 'self'; frame-ancestors 'none'")

@app.after_request
def headers(r):
    p = request.path
    if p.startswith("/static/assets/"):
        r.headers["Cache-Control"] = "public, max-age=86400"
    elif p in ("/", "/robots.txt", "/sitemap.xml"):
        r.headers["Cache-Control"] = "no-cache"   # revalidation (ETag) au lieu de no-store : meilleur pour le SEO et la vitesse
    else:
        r.headers["Cache-Control"] = "no-store"
    r.headers.setdefault("Content-Security-Policy", CSP)
    r.headers.setdefault("X-Content-Type-Options", "nosniff")
    r.headers.setdefault("X-Frame-Options", "DENY")
    r.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    r.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    if ON_HEROKU:
        r.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if p.startswith("/api/") or p == "/static/index.html":
        r.headers["X-Robots-Tag"] = "noindex, nofollow"   # jamais d'index sur l'API ni sur la copie /static/index.html
    return r

@app.get("/")
def index(): return send_from_directory("static", "index.html")

@app.get("/favicon.ico")
def favicon(): return send_from_directory("static", "favicon.ico", max_age=86400)

@app.get("/robots.txt")
def robots():
    txt = f"User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /static/index.html\n\nSitemap: {PUBLIC_URL}/sitemap.xml\n"
    return Response(txt, mimetype="text/plain")

@app.get("/sitemap.xml")
def sitemap():
    today = dt.date.today().isoformat()
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           f'  <url><loc>{PUBLIC_URL}/</loc><lastmod>{today}</lastmod><changefreq>monthly</changefreq><priority>1.0</priority></url>\n</urlset>\n')
    return Response(xml, mimetype="application/xml")

try:
    ensure_indexes()
except PyMongoError as e:
    print("ATTENTION: MongoDB injoignable :", e)

if __name__ == "__main__":
    if os.environ.get("APP_PASSWORD", "changeme") == "changeme":
        print("ATTENTION: mot de passe par defaut (changeme). Definissez APP_PASSWORD.")
    app.run(host=os.environ.get("HOST", "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"), port=int(os.environ.get("PORT", 5000)))
