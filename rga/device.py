"""Cookie « appareil connu » : le VERROU DE COMPTE ne s'applique pas au navigateur où ce compte s'est déjà connecté.

Problème corrigé : le verrou par compte (20 échecs, toutes IP confondues) permettait à n'importe qui, depuis quelques IP, de
bloquer l'administrateur ou un superviseur indéfiniment, même avec le bon mot de passe. Maintenant, un navigateur qui s'est
connecté avec succès reçoit un cookie signé (HttpOnly, 30 jours) lié au compte ET à son mot de passe actuel : tant qu'il le
présente, le verrou de compte ne le concerne pas. Un attaquant n'a pas ce cookie : pour lui, le verrou reste entier.
Ce cookie ne remplace jamais le mot de passe et ne lève pas les limites par IP ni par couple (IP, identifiant).
Il devient invalide si le mot de passe change, si la clé secrète change ou au bout de 30 jours.
"""
from flask import current_app, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

from .auth import fingerprint
from .ctx import cfg

DAYS = 30


def name():
    return "__Host-rga_dev" if cfg.production else "rga_dev"   # __Host- : Secure + Path=/ + sans Domain (HTTPS, donc production)


def _ser():
    return URLSafeTimedSerializer(current_app.secret_key, salt="rga-device")


def known(ident, acc):
    """True si la requête porte un cookie valide pour CE compte et son mot de passe actuel."""
    token = request.cookies.get(name())
    if not token or not acc:
        return False
    try:
        d = _ser().loads(token, max_age=DAYS * 86400)
    except BadSignature:
        return False
    return isinstance(d, dict) and d.get("a") == ident.lower() and d.get("pv") == fingerprint(acc["seal"])


def issue(resp, ident, acc):
    resp.set_cookie(name(), _ser().dumps({"a": ident.lower(), "pv": fingerprint(acc["seal"])}), max_age=DAYS * 86400,
                    secure=cfg.production, httponly=True, samesite="Lax", path="/")
