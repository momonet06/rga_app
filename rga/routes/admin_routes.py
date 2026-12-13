"""Administration : comptes superviseurs et export Excel."""
import datetime as dt
import io
import secrets

from flask import Blueprint, jsonify, send_file
from pymongo import ASCENDING, DESCENDING
from werkzeug.security import generate_password_hash

from pymongo.errors import DuplicateKeyError

from ..audit import ACTIONS_FR, summary
from ..auth import admin, set_user_hash
from ..ctx import cfg, db
from ..db import CI
from ..exc import ValidationError
from .. import clock
from ..http import body
from ..notes import TUNIS
from ..validation import SHEETS
from .data_routes import read_ref

bp = Blueprint("admin", __name__)

EXPORT_AUDIT_MAX = 50000   # entrées du journal exportées (les plus récentes) : borne la mémoire du classeur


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
    if not (db.supervisors.count_documents({"code": code}, limit=1) or db.observers.count_documents({"code": code}, limit=1)):
        return jsonify(error="Compte inconnu"), 404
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


def _next_observer_code():
    """Premier code libre « O01 », « O02 »… (jamais celui d'un superviseur ni d'un observateur existant)."""
    pris = {x["code"] for x in db.observers.find({}, {"code": 1})} | {x["code"] for x in db.supervisors.find({}, {"code": 1})}
    n = 1
    while f"O{n:02d}" in pris:
        n += 1
    return f"O{n:02d}"


@bp.get("/api/observers")
@admin
def observers_list():
    actifs = {u["code"] for u in db.users.find({}, {"code": 1})}
    return jsonify([{"code": o["code"], "nom": o["nom"], "actif": o["code"] in actifs} for o in db.observers.find().sort("_id", ASCENDING)])


@bp.post("/api/observers")
@admin
def observers_add():
    """Crée un compte observateur (lecture seule) avec un mot de passe temporaire, affiché une seule fois."""
    nom = " ".join(str(body().get("nom", "")).split())
    if not nom:
        raise ValidationError("Le nom est obligatoire")
    if len(nom) > 60:
        raise ValidationError("Nom trop long (60 caractères maximum)")
    if db.observers.count_documents({"nom": nom}, limit=1, collation=CI):
        raise ValidationError("Cet observateur existe déjà")
    for _ in range(3):
        code = _next_observer_code()
        try:
            db.observers.insert_one({"code": code, "nom": nom})
            break
        except DuplicateKeyError:   # deux créations simultanées : on prend le code suivant
            continue
    else:
        raise ValidationError("Création impossible, réessayez")
    pw = secrets.token_urlsafe(8)
    set_user_hash(code, generate_password_hash(pw), must_change=True)   # temporaire : à remplacer à la 1re connexion
    return jsonify(ok=True, code=code, nom=nom, password=pw)


@bp.delete("/api/observers/<code>")
@admin
def observers_del(code):
    """Supprime l'observateur et son compte (ses sessions en cours sont invalidées)."""
    if not db.observers.count_documents({"code": code}, limit=1):
        return jsonify(error="Inconnu"), 404
    db.observers.delete_one({"code": code})
    db.users.delete_one({"code": code})
    return jsonify(ok=True)


class _Feuille:
    """Écrit des lignes dans une feuille openpyxl en temps constant par ligne.

    Avant, chaque ligne appelait `ws.max_row`, qu'openpyxl recalcule sur toutes les cellules à chaque appel : l'export devenait
    quadratique (154 s pour 30 000 lignes, mesuré ; gunicorn coupe à 60 s, donc l'export échouait). Ici le numéro de ligne est compté.
    """

    def __init__(self, ws):
        self.ws, self.n = ws, 0

    def ligne(self, valeurs, date_col1=False):
        self.ws.append(valeurs)
        self.n += 1
        if date_col1:
            self.ws.cell(self.n, 1).number_format = "dd/mm/yyyy"
        for j, v in enumerate(valeurs, 1):
            if isinstance(v, str) and v.startswith("="):   # une valeur commençant par « = » reste du texte (anti formula-injection)
                self.ws.cell(self.n, j).data_type = "s"


@bp.get("/api/export")
@admin
def export():
    """Génère un classeur Excel à la volée à partir de MongoDB (sauvegarde lisible)."""
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for name, sheet in SHEETS.items():
        f = _Feuille(wb.create_sheet(name))
        f.ligne(sheet["cols"])
        for r in db[name].find().sort("_id", ASCENDING):
            f.ligne([r.get(c) for c in sheet["cols"]], date_col1=True)
    f = _Feuille(wb.create_sheet("Journal"))   # piste d'audit : qui a créé / modifié / supprimé quoi (les plus récentes d'abord)
    f.ligne(["Date (heure de Tunis)", "Compte", "Nom", "Action", "Feuille", "Ligne", "Détail"])
    for e in db.audit.find({}).sort("_id", DESCENDING).limit(EXPORT_AUDIT_MAX):
        quand = e["at"].replace(tzinfo=dt.timezone.utc).astimezone(TUNIS).strftime("%d/%m/%Y %H:%M:%S")
        f.ligne([quand, e.get("actor"), e.get("actor_name"), ACTIONS_FR.get(e.get("action"), e.get("action")), e.get("sheet"), e.get("ref"), summary(e)])
    for name, rows in read_ref().items():
        ws = wb.create_sheet("ref_" + name)
        if rows:
            f = _Feuille(ws)
            f.ligne(list(rows[0].keys()))
            for r in rows:
                f.ligne(list(r.values()))
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="suivi_rga.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
