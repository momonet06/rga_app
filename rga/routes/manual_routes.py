"""Manuels d'utilisation (PDF) : GET /api/manual/<admin|superviseur>.
L'administrateur peut télécharger les deux (il transmet celui du superviseur) ; un superviseur ne peut télécharger que le sien."""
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
    if role == "admin" and session.get("role") != "admin":
        return jsonify(error="Réservé à l’administrateur"), 403
    now = dt.datetime.fromtimestamp(clock.now(), TUNIS)
    data = manual.build(role, now, cfg.idle_seconds, cfg.max_session_seconds)
    return send_file(io.BytesIO(data), mimetype="application/pdf", as_attachment=True, download_name=manual.FICHIERS[role])
