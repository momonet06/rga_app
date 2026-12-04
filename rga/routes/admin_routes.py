"""Administration : comptes superviseurs et export Excel."""
import io
import secrets

from flask import Blueprint, jsonify, send_file
from pymongo import ASCENDING
from werkzeug.security import generate_password_hash

from ..auth import admin, set_user_hash
from ..ctx import cfg, db
from ..exc import ValidationError
from .. import clock
from ..http import body
from ..validation import SHEETS
from .data_routes import read_ref

bp = Blueprint("admin", __name__)


@bp.get("/api/users")
@admin
def users_list():
    actifs = {u["code"] for u in db.users.find({}, {"code": 1})}
    return jsonify([{"code": s["code"], "nom": s["nom"], "actif": s["code"] in actifs}
                    for s in db.supervisors.find().sort("_id", ASCENDING)])


def presence_data():
    """Superviseurs ayant un compte : en ligne ou non, dernière connexion et dernier accès (secondes epoch)."""
    now = clock.now()
    comptes = {u["code"]: u for u in db.users.find({})}
    rows = []
    for s in db.supervisors.find().sort("_id", ASCENDING):
        u = comptes.get(s["code"])
        if not u:
            continue
        seen = u.get("last_seen")
        rows.append({"code": s["code"], "nom": s["nom"], "last_login": u.get("last_login"), "last_seen": seen,
                     "en_ligne": bool(u.get("online") and seen and now - seen <= cfg.idle_seconds)})
    rows.sort(key=lambda r: (not r["en_ligne"], -(r["last_seen"] or 0), r["nom"]))
    return dict(now=now, superviseurs=rows)


@bp.get("/api/presence")
@admin
def presence():
    return jsonify(presence_data())


@bp.post("/api/users/<code>/password")
@admin
def users_pwd(code):
    if not db.supervisors.count_documents({"code": code}, limit=1):
        return jsonify(error="Superviseur inconnu"), 404
    pw = str(body().get("password") or "").strip()[:256]
    if pw and len(pw) < 8:
        raise ValidationError("8 caractères minimum")
    pw = pw or secrets.token_urlsafe(8)
    set_user_hash(code, generate_password_hash(pw), must_change=True)   # temporaire : à remplacer à la 1re connexion
    return jsonify(ok=True, password=pw, must_change=True)


@bp.delete("/api/users/<code>")
@admin
def users_del(code):
    db.users.delete_one({"code": code})
    return jsonify(ok=True)


def _as_text(ws):
    """Une valeur commençant par « = » reste du texte (anti formula-injection)."""
    for c in ws[ws.max_row]:
        if c.data_type == "f":
            c.data_type = "s"


@bp.get("/api/export")
@admin
def export():
    """Génère un classeur Excel à la volée à partir de MongoDB (sauvegarde lisible)."""
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for name, cfg in SHEETS.items():
        ws = wb.create_sheet(name)
        ws.append(cfg["cols"])
        for r in db[name].find().sort("_id", ASCENDING):
            ws.append([r.get(c) for c in cfg["cols"]])
            ws.cell(ws.max_row, 1).number_format = "dd/mm/yyyy"
            _as_text(ws)
    for name, rows in read_ref().items():
        ws = wb.create_sheet("ref_" + name)
        if rows:
            ws.append(list(rows[0].keys()))
            for r in rows:
                ws.append(list(r.values()))
                _as_text(ws)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="suivi_rga.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
