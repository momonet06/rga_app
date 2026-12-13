"""Authentification : sessions, décorateurs, expiration par inactivité."""
import hashlib
import hmac
import secrets
import threading
from functools import wraps

from flask import current_app, g, jsonify, request, session

from . import clock
from .ctx import cfg, db


def get_user(code):
    return db.users.find_one({"code": code})


def set_user_hash(code, h, must_change=False):
    """Enregistre le hash. `must_change` : mot de passe temporaire, à remplacer à la prochaine connexion."""
    db.users.update_one({"code": code}, {"$set": {"hash": h, "must_change": bool(must_change)}}, upsert=True)


# Tant que le mot de passe temporaire n'est pas remplacé, seuls ces points d'accès répondent (au superviseur concerné).
MUST_CHANGE_OK = ("/api/profile/password", "/api/ping")


PRESENCE_EVERY = 30   # secondes : écriture de « dernier accès » au plus une fois par 30 s et par superviseur


def mark_presence(code, login=False, online=True):
    """Enregistre le dernier accès d'un superviseur (`last_seen`), sa dernière connexion (`last_login`) et son état."""
    now = clock.now()
    fields = {"last_seen": now, "online": online}
    if login:
        fields["last_login"] = now
    db.users.update_one({"code": code}, {"$set": fields})


def touch(u):
    """Rafraîchit le dernier accès à chaque requête authentifiée, sans écrire en base plus d'une fois par PRESENCE_EVERY."""
    if not u.get("online") or clock.now() - u.get("last_seen", 0) >= PRESENCE_EVERY:
        mark_presence(u["code"])


def fingerprint(pw_hash):
    """Empreinte non réversible du hash du mot de passe, stockée dans la session.

    Si le mot de passe change (ou le compte est désactivé), l'empreinte ne correspond plus : session invalidée.
    (Le cookie Flask est signé mais lisible : on n'y met jamais un morceau du hash lui-même.)
    """
    key = current_app.secret_key
    key = key.encode() if isinstance(key, str) else key
    return hmac.new(key, pw_hash.encode(), hashlib.sha256).hexdigest()[:16]


# Sessions révoquées (déconnexion). Le cookie de session est signé côté client : sans cette liste, un cookie copié avant la déconnexion
# restait utilisable jusqu'à l'expiration par inactivité. En mémoire du processus (une seule instance) : une entrée n'a d'intérêt que
# `idle_seconds` après la révocation, au-delà la session est expirée de toute façon ; un redémarrage ne rouvre donc qu'une fenêtre très courte.
_REVOKED = {}
_REVOKED_LOCK = threading.Lock()
REVOKED_MAX = 5000


def revoke(sid):
    """Invalide côté serveur la session `sid` (déconnexion volontaire)."""
    if not sid:
        return
    now = clock.now()
    with _REVOKED_LOCK:
        if len(_REVOKED) >= REVOKED_MAX:
            for k in [k for k, until in _REVOKED.items() if until <= now]:
                del _REVOKED[k]
            if len(_REVOKED) >= REVOKED_MAX:                    # toujours plein : on sacrifie la plus ancienne
                del _REVOKED[min(_REVOKED, key=_REVOKED.get)]
        _REVOKED[sid] = now + cfg.idle_seconds + 60


def session_revoked():
    """True si la session du cookie est inutilisable : révoquée par une déconnexion, ou (administrateur) mot de passe changé.

    L'empreinte `pv` de l'administrateur dérive de APP_PASSWORD : changer ce mot de passe invalide aussitôt toutes les sessions admin
    (avant, elles survivaient jusqu'à leur expiration). Les sessions d'un superviseur / observateur sont contrôlées dans `_check` (base)."""
    if not session.get("ok"):
        return False
    sid = session.get("sid")
    if sid and sid in _REVOKED:
        return True
    return session.get("role") == "admin" and session.get("pv") != fingerprint(cfg.password)


def begin_session(role, name, sup=None, pw_hash=None, must_change=False, uid=None):
    """`sup` : code du superviseur (None pour les autres rôles). `uid` : code du compte (superviseur ou observateur) dans `users`.
    `pw_hash` : valeur stable liée au mot de passe (hash du superviseur ; mot de passe de l'administrateur), dont l'empreinte invalide la session si elle change."""
    now = clock.now()
    session.clear()
    session.permanent = True
    session.update(ok=True, role=role, name=name, sup=sup, uid=uid or sup, pv=fingerprint(pw_hash) if pw_hash else None,
                   sid=secrets.token_hex(8), t0=now, last=now, mc=bool(must_change))


def idle_left():
    """Secondes avant expiration par inactivité (0 si pas de session)."""
    if not session.get("ok"):
        return 0
    return max(0, int(cfg.idle_seconds - (clock.now() - session.get("last", 0))))


def session_payload():
    ok = bool(session.get("ok"))
    out = dict(ok=ok, role=session.get("role"), name=session.get("name"),
               idle_max=cfg.idle_seconds, idle_ttl=idle_left(), expired=bool(g.get("expired")),
               must_change=bool(ok and session.get("mc")))
    if ok and session.get("role") == "observateur":
        out["code"] = session.get("uid")
    if ok and session.get("role") == "admin":
        out["contact"] = {"name": cfg.owner_name, "phone": cfg.owner_phone}   # visible seulement une fois connecté
        out["totp"] = cfg.admin_totp_key is not None
    return out


def unauthorized():
    expired = bool(g.get("expired"))
    msg = "Session expirée après inactivité" if expired else "Non authentifié"
    return jsonify(error=msg, expired=expired), 401


# Compte « observateur » : lecture seule. Liste fermée des seuls accès autorisés (tout le reste est refusé, quelle que soit la route).
OBSERVER_OK = {("GET", "/api/data"), ("GET", "/api/carto"), ("GET", "/api/changes"), ("POST", "/api/ping"),
               ("POST", "/api/profile/password"), ("GET", "/api/manual/observateur")}


def _check(quiet):
    """None si la session est valide, sinon la réponse 401. `quiet` : ne pas rafraîchir le « dernier accès » du superviseur."""
    if not session.get("ok"):
        return unauthorized()
    role = session.get("role")
    if role in ("superviseur", "observateur"):
        u = get_user(session.get("uid") or session.get("sup"))
        if not u or session.get("pv") != fingerprint(u["hash"]):
            session.clear()   # compte désactivé ou mot de passe changé/réinitialisé : session invalidée
            return unauthorized()
        if u.get("must_change") and request.path not in MUST_CHANGE_OK:   # contrôle côté serveur, pas seulement dans l'interface
            return jsonify(error="Vous devez d’abord remplacer votre mot de passe temporaire", must_change=True), 403
        if role == "observateur" and (request.method, request.path) not in OBSERVER_OK:
            return jsonify(error="Compte en lecture seule : accès refusé"), 403
        if role == "superviseur" and not quiet:
            touch(u)
    return None


def auth(f):
    @wraps(f)
    def w(*a, **k):
        return _check(False) or f(*a, **k)
    return w


def watch(f):
    """Comme `auth`, pour les sondages automatiques du navigateur : ils ne comptent pas comme une activité de l'utilisateur."""
    @wraps(f)
    def w(*a, **k):
        return _check(True) or f(*a, **k)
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
