"""Application RGA 2026/2027 – suivi des entretiens (CRDA Nabeul)."""
import os

from flask import Flask
from werkzeug.security import generate_password_hash

from .cache import PayloadCache
from .config import BASE, Settings
from .db import init_db
from .errors import register_errors
from .routes import register_routes
from .security import init_security
from .site import build_shell
from .throttle import Throttle


def create_app(env=None, dotenv=True):
    """Fabrique de l'application. `env`/`dotenv` servent surtout aux tests."""
    s = Settings(env, dotenv)
    app = Flask(__name__, static_folder=os.path.join(BASE, "static"), static_url_path="/static")
    app.secret_key = s.secret_key or os.urandom(32)   # en production : obligatoire (vérifié dans Settings)
    app.extensions["rga.settings"] = s
    app.extensions["rga.throttle"] = Throttle()
    app.extensions["rga.data_cache"] = PayloadCache()
    app.extensions["rga.admin_hash"] = generate_password_hash(s.password or "changeme")
    app.extensions["rga.shell"] = build_shell(s.public_url, s.idle_seconds)
    if s.production:
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    init_db(app, s)
    init_security(app, s)
    register_errors(app)
    register_routes(app)
    return app
