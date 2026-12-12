from .admin_routes import bp as admin_bp
from .audit_routes import bp as audit_bp
from .auth_routes import bp as auth_bp
from .carto_routes import bp as carto_bp
from .data_routes import bp as data_bp
from .live_routes import bp as live_bp
from .manual_routes import bp as manual_bp
from .notes_routes import bp as notes_bp
from .report_routes import bp as report_bp
from .site_routes import bp as site_bp


def register_routes(app):
    # Ordre : les routes statiques (/api/login, /api/users…) priment de toute façon sur /api/<name>.
    for bp in (site_bp, auth_bp, admin_bp, audit_bp, live_bp, notes_bp, manual_bp, carto_bp, report_bp, data_bp):
        app.register_blueprint(bp)
