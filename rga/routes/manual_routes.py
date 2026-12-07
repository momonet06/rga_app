"""Manuels d'utilisation (PDF) : GET /api/manual/<admin|superviseur|observateur>.
L'administrateur peut télécharger les trois (il transmet les autres) ; un superviseur ou un observateur ne télécharge que le sien."""
import datetime as dt
import io

from flask import Blueprint, abort, jsonify, send_file, session

from .. import clock, manual
from ..auth import auth
from ..ctx import cfg
from ..notes import TUNIS

bp = Blueprint("manual", __name__)


@bp.get("/api/manual/<role>")
@auth
def manual_pdf(role):
    if role not in manual.ROLES:
        abort(404)
    if session.get("role") != "admin" and role != session.get("role"):   # chacun ne télécharge que son manuel ; l'administrateur les a tous
        return jsonify(error="Réservé à l’administrateur" if role == "admin" else "Accès refusé"), 403
    now = dt.datetime.fromtimestamp(clock.now(), TUNIS)
    data = manual.build(role, now, cfg.idle_seconds, cfg.max_session_seconds)
    return send_file(io.BytesIO(data), mimetype="application/pdf", as_attachment=True, download_name=manual.FICHIERS[role])
