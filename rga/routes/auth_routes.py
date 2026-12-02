"""Connexion, déconnexion, état de session, maintien d'activité, changement de mot de passe."""
import time

from flask import Blueprint, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from ..auth import auth, begin_session, fingerprint, get_user, mark_presence, session_payload, set_user_hash
from ..ctx import admin_hash, cfg, db, throttle
from ..db import CI
from ..http import body

bp = Blueprint("auth", __name__)

DUMMY = generate_password_hash("x")   # hash factice : temps de réponse identique si l'identifiant n'existe pas


def too_many(wait):
    r = jsonify(error="Trop de tentatives, réessayez dans quelques minutes.")
    r.status_code = 429
    r.headers["Retry-After"] = str(int(wait) + 1)
    return r


@bp.post("/api/login")
def login():
    ip = request.remote_addr or "?"
    wait = throttle.retry_after(ip)
    if wait > 0:
        return too_many(wait)
    d = body()
    ident, pw = str(d.get("login", "")).strip()[:64], str(d.get("password", ""))[:256]
    ok, role, name, sup, pw_hash = False, None, None, None, None
    if ident.lower() == cfg.admin_login:
        ok = check_password_hash(admin_hash(), pw)
        role, name = "admin", "Administrateur"
    else:
        s = db.supervisors.find_one({"code": ident}, collation=CI) if ident else None
        u = get_user(s["code"]) if s else None
        ok = check_password_hash(u["hash"] if u else DUMMY, pw) and bool(u)
        if ok:
            role, name, sup, pw_hash = "superviseur", s["nom"], s["code"], u["hash"]
    if ok:
        throttle.reset(ip)
        begin_session(role, name, sup, pw_hash)
        if sup:
            mark_presence(sup, login=True)
        return jsonify(session_payload())
    throttle.fail(ip)
    time.sleep(1)   # ralentit le brute-force
    return jsonify(error="Identifiant ou mot de passe incorrect"), 401


@bp.post("/api/logout")
def logout():
    if session.get("ok") and session.get("role") == "superviseur":
        mark_presence(session.get("sup"), online=False)   # déconnexion volontaire : hors ligne immédiatement
    session.clear()
    return jsonify(ok=True)


@bp.get("/api/session")
def session_status():
    return jsonify(session_payload())   # lecture seule : ne prolonge pas la session


@bp.post("/api/ping")
@auth
def ping():
    """Signal d'activité envoyé par le navigateur : l'authentification a déjà prolongé la session."""
    return jsonify(ok=True, idle_ttl=session_payload()["idle_ttl"])


@bp.post("/api/profile/password")
@auth
def change_pwd():
    if session.get("role") != "superviseur":
        return jsonify(error="Le mot de passe administrateur se modifie dans les variables d’environnement"), 400
    d = body()
    cur, new = str(d.get("current", ""))[:256], str(d.get("new", ""))[:256]
    code = session["sup"]
    key = "pw:" + code
    wait = throttle.retry_after(key)
    if wait > 0:
        return too_many(wait)
    err = None
    u = get_user(code)
    if not u or not check_password_hash(u["hash"], cur):
        throttle.fail(key)
        err = "Mot de passe actuel incorrect"
    elif len(new) < 8:
        err = "Le nouveau mot de passe doit contenir au moins 8 caractères"
    elif new == cur or new.lower() == code.lower():
        err = "Choisissez un mot de passe différent de l’actuel et de votre identifiant"
    else:
        h = generate_password_hash(new)
        set_user_hash(code, h)
        session["pv"] = fingerprint(h)   # la session courante reste valide, les autres sont invalidées
    if err:
        time.sleep(1)
        return jsonify(error=err), 400
    throttle.reset(key)
    return jsonify(ok=True)
