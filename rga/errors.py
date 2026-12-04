"""Gestionnaires d'erreurs : JSON pour l'API, vraie page 404 (code 404, noindex) pour le reste."""
from flask import Response, jsonify, request
from pymongo.errors import PyMongoError

from .exc import ValidationError

NOT_FOUND_HTML = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>Page introuvable | RGA Nabeul</title>
<style>body{font:16px/1.6 system-ui,sans-serif;margin:0;display:grid;place-items:center;min-height:100vh;
background:#F3F5F2;color:#1A261C}main{max-width:420px;padding:24px;text-align:center}
a{color:#1B7F4C;font-weight:600}@media(prefers-color-scheme:dark){body{background:#121A14;color:#E8EFE8}a{color:#4FC084}}
</style></head><body><main><h1>Page introuvable</h1>
<p>L’adresse demandée n’existe pas.</p><p><a href="/">Retour à l’accueil</a></p></main></body></html>
"""


def _is_api():
    return request.path.startswith("/api/")


def register_errors(app):
    @app.errorhandler(403)
    def forbidden(e):
        return jsonify(error="Accès refusé"), 403

    @app.errorhandler(404)
    def not_found(e):
        if _is_api():
            return jsonify(error="Inconnu"), 404
        return Response(NOT_FOUND_HTML, status=404, mimetype="text/html")

    @app.errorhandler(405)
    def not_allowed(e):
        return jsonify(error="Méthode non autorisée"), 405

    @app.errorhandler(ValidationError)
    def bad(e):
        return jsonify(error=str(e)), 400

    @app.errorhandler(413)
    def too_large(e):
        return jsonify(error="Requête trop volumineuse"), 413

    @app.errorhandler(500)
    def server_error(e):
        app.logger.exception("Erreur interne")
        return jsonify(error="Erreur interne du serveur"), 500

    @app.errorhandler(PyMongoError)
    def db_error(e):
        app.logger.exception("Erreur MongoDB")
        return jsonify(error="Base de données indisponible, réessayez dans un instant."), 503
