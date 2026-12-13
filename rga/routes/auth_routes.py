"""Connexion, déconnexion, état de session, maintien d'activité, changement de mot de passe."""
import re

from flask import Blueprint, current_app, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from .. import device, mfa
from ..auth import auth, begin_session, fingerprint, get_user, mark_presence, revoke, session_payload, set_user_hash
from ..ctx import admin_hash, cfg, db, throttle
from ..db import CI
from ..http import body

bp = Blueprint("auth", __name__)

DUMMY = generate_password_hash("x")   # hash factice : temps de réponse identique si l'identifiant n'existe pas


_CODE = re.compile(r"[A-Za-z]{1,2}\d{1,3}")   # S01, O02, E12…


def who(ident):
    """Identifiant à écrire dans les journaux : seulement un code de compte (ou l'administrateur), sinon « ? ».
    Un mot de passe tapé par erreur dans le champ identifiant ne doit pas finir dans les journaux."""
    return ident.lower() if ident.lower() == cfg.admin_login or _CODE.fullmatch(ident) else "?"


def too_many(wait):
    r = jsonify(error="Trop de tentatives, réessayez dans quelques minutes.")
    r.status_code = 429
    r.headers["Retry-After"] = str(int(wait) + 1)
    return r


ACCOUNT_MAX_FAILS = 20   # échecs cumulés sur un même identifiant, toutes IP confondues (verrou par compte)
IP_MAX_FAILS = 30        # échecs cumulés depuis une même IP, tous identifiants confondus
MFA_MAX_FAILS = 10       # codes de vérification faux pour un même compte (même mot de passe juste : ça ne se devine pas)


def find_account(ident):
    """Compte de l'identifiant : dict(role, name, sup, uid, hash, seal, must), ou None s'il n'existe pas / n'a pas de mot de passe.
    `seal` : valeur stable liée au mot de passe, pour le cookie « appareil connu » (le hash de l'admin change à chaque démarrage)."""
    if ident.lower() == cfg.admin_login:
        return dict(role="admin", name="Administrateur", sup=None, uid=None, hash=admin_hash(), seal=cfg.password, must=False)
    if not ident:
        return None
    s, kind = db.supervisors.find_one({"code": ident}, collation=CI), "superviseur"
    if not s:   # sinon, compte observateur (lecture seule)
        s, kind = db.observers.find_one({"code": ident}, collation=CI), "observateur"
    u = get_user(s["code"]) if s else None
    if not u:
        return None
    return dict(role=kind, name=s["nom"], sup=s["code"] if kind == "superviseur" else None, uid=s["code"],
                hash=u["hash"], seal=u["hash"], must=bool(u.get("must_change")))


@bp.post("/api/login")
def login():
    ip = request.remote_addr or "?"
    d = body()
    ident, pw = str(d.get("login", "")).strip()[:64], str(d.get("password", ""))[:256]
    code = str(d.get("totp", "")).strip()[:16]
    # clés : (ip, identifiant), identifiant seul (verrou du compte), ip seule (pulvérisation de mots de passe), codes de vérification
    k_pair, k_acct, k_ip, k_mfa = ("login", ip, ident.lower()), ("acct", ident.lower()), ("ip", ip), ("mfa", ident.lower())
    # « Appareil connu » : ce navigateur s'est déjà connecté à ce compte (cookie signé, device.py) => le verrou de COMPTE ne s'applique
    # pas à lui (sinon quelques IP suffisaient à bloquer l'administrateur). Lecture en base seulement si le cookie est présent.
    acc, dev_ok = None, False
    if request.cookies.get(device.name()):
        acc = find_account(ident)
        dev_ok = device.known(ident, acc)
    wait = throttle.retry_after(k_pair, k_ip, k_mfa, *(() if dev_ok else (k_acct,)))
    if wait > 0:
        current_app.logger.info("login_bloque ip=%s compte=%s attente=%ds", ip, who(ident), int(wait) + 1)
        return too_many(wait)
    acc = acc or find_account(ident)
    ok = check_password_hash(acc["hash"] if acc else DUMMY, pw) and bool(acc)   # hash factice si le compte n'existe pas : même durée
    mfa_failed = False
    if ok and acc["role"] == "admin" and mfa.enabled():
        if not code:   # mot de passe juste, second facteur attendu : pas un échec (le navigateur redemande avec le code)
            current_app.logger.info("login_2fa_requis ip=%s compte=%s", ip, who(ident))
            return jsonify(error="Code de vérification requis", totp_required=True), 401
        if not mfa.accept(code):
            ok, mfa_failed = False, True
    if ok:
        # ne remet à zéro que les compteurs de CET identifiant : jamais celui de l'IP, ni ceux d'un autre compte
        throttle.reset(k_pair)
        throttle.reset(k_acct)
        throttle.reset(k_mfa)
        begin_session(acc["role"], acc["name"], acc["sup"], acc["seal"], acc["must"], acc["uid"])
        if acc["sup"]:
            mark_presence(acc["sup"], login=True)
        current_app.logger.info("login_ok ip=%s compte=%s role=%s 2fa=%s", ip, who(ident), acc["role"],
                                "oui" if acc["role"] == "admin" and mfa.enabled() else "non")
        resp = jsonify(session_payload())
        device.issue(resp, ident, acc)
        return resp
    current_app.logger.warning("login_echec ip=%s compte=%s%s", ip, who(ident), " cause=code_2fa" if mfa_failed else "")   # sans cette trace, une attaque par force brute reste invisible
    throttle.fail(k_pair)
    if not dev_ok:
        throttle.fail(k_acct, ACCOUNT_MAX_FAILS)
    throttle.fail(k_ip, IP_MAX_FAILS)
    if mfa_failed:
        throttle.fail(k_mfa, MFA_MAX_FAILS)
        return jsonify(error="Code de vérification incorrect", totp_required=True), 401
    return jsonify(error="Identifiant ou mot de passe incorrect"), 401   # refus immédiat : aucun thread bloqué par un sleep


@bp.post("/api/logout")
def logout():
    if session.get("ok") and session.get("role") == "superviseur":
        mark_presence(session.get("sup"), online=False)   # déconnexion volontaire : hors ligne immédiatement
    revoke(session.get("sid"))   # le cookie copié avant la déconnexion ne doit plus servir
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
    if session.get("role") not in ("superviseur", "observateur"):
        return jsonify(error="Le mot de passe administrateur se modifie dans les variables d’environnement"), 400
    d = body()
    cur, new = str(d.get("current", ""))[:256], str(d.get("new", ""))[:256]
    code = session.get("uid") or session["sup"]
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
        set_user_hash(code, h)   # must_change retombe à False
        session["mc"] = False
        session["pv"] = fingerprint(h)   # la session courante reste valide, les autres sont invalidées
    if err:
        return jsonify(error=err), 400
    throttle.reset(key)
    return jsonify(ok=True)
