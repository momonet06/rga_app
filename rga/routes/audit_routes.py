"""Consultation de la piste d'audit des saisies (administrateur uniquement, lecture seule)."""
from flask import Blueprint, jsonify, request
from pymongo import DESCENDING

from ..audit import ACTIONS
from ..auth import admin
from ..ctx import db
from ..validation import SHEETS
from .data_routes import to_oid

bp = Blueprint("audit", __name__)

DEFAULT_LIMIT, MAX_LIMIT = 100, 500


def present(e):
    out = {"id": str(e["_id"]), "at": e["at"].isoformat() + "Z", "actor": e.get("actor"), "actor_name": e.get("actor_name"),
           "role": e.get("role"), "action": e.get("action"), "sheet": e.get("sheet"), "ref": e.get("ref")}
    for k in ("batch", "before", "after", "changes"):
        if k in e:
            out[k] = e[k]
    return out


@bp.get("/api/audit")
@admin
def audit_list():
    """Entrées les plus récentes d'abord. Filtres : sheet, action, actor (code), ref (id de la ligne). Pagination : `before` = `next`
    de la page précédente. Les valeurs des filtres sont comparées telles quelles (jamais interprétées comme un opérateur MongoDB)."""
    q = request.args
    flt = {}
    if q.get("sheet") in SHEETS:
        flt["sheet"] = q["sheet"]
    if q.get("action") in ACTIONS:
        flt["action"] = q["action"]
    if q.get("actor"):
        flt["actor"] = q["actor"][:32]
    if q.get("ref"):
        flt["ref"] = q["ref"][:32]
    if q.get("before"):
        flt["_id"] = {"$lt": to_oid(q["before"])}
    try:
        limit = min(MAX_LIMIT, max(1, int(q.get("limit", DEFAULT_LIMIT))))
    except ValueError:
        limit = DEFAULT_LIMIT
    rows = list(db.audit.find(flt).sort("_id", DESCENDING).limit(limit + 1))
    more = len(rows) > limit
    rows = rows[:limit]
    return jsonify(items=[present(e) for e in rows], next=str(rows[-1]["_id"]) if more else None)
