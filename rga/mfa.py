"""Double authentification de l'administrateur (TOTP). Active seulement si ADMIN_TOTP_SECRET est défini.

Le dernier pas de temps accepté est gardé en mémoire (comme le limiteur de tentatives : un seul worker) pour qu'un code
ne serve qu'une fois ; un redémarrage ne rouvre qu'une fenêtre de 90 s au plus.
"""
import threading

from flask import current_app

from . import clock, totp
from .ctx import cfg


def init(app):
    app.extensions["rga.totp"] = {"lock": threading.Lock(), "last": 0}


def enabled():
    return cfg.admin_totp_key is not None


def accept(code):
    """True si le code est valide ET jamais utilisé (le verrou rend « vérifier puis marquer » atomique entre threads)."""
    st = current_app.extensions["rga.totp"]
    with st["lock"]:
        step = totp.verify(cfg.admin_totp_key, code, clock.now(), st["last"])
        if step is None:
            return False
        st["last"] = step
        return True
