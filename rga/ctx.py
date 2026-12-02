"""Accès aux objets partagés de l'application courante (configuration, base MongoDB, limiteur)."""
from flask import current_app
from werkzeug.local import LocalProxy

cfg = LocalProxy(lambda: current_app.extensions["rga.settings"])
db = LocalProxy(lambda: current_app.extensions["rga.db"])
throttle = LocalProxy(lambda: current_app.extensions["rga.throttle"])


def admin_hash():
    """Hash du mot de passe administrateur (calculé une fois au démarrage)."""
    return current_app.extensions["rga.admin_hash"]
