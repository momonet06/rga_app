"""Temps réel : sondage léger du navigateur (numéro de révision + état des connexions pour l'administrateur)."""
from flask import Blueprint, jsonify, request, session

from .. import rev
from ..auth import watch
from .admin_routes import presence_data

bp = Blueprint("live", __name__)


@bp.get("/api/changes")
@watch
def changes():
    """Ne prolonge pas la session et ne compte pas comme une activité du superviseur (voir security.NO_REFRESH et auth.watch)."""
    out = {"rev": rev.current()}
    if session.get("role") == "admin" and request.args.get("presence") == "1":   # à la demande : seulement si la card est affichée
        out["presence"] = presence_data()
    return jsonify(out)
