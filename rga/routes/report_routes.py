"""Rapport PDF d'avancement par délégation (jour, semaine, mois) avec graphiques : GET /api/report/pdf (administrateur uniquement).

Paramètres facultatifs : `du` et `au` (AAAA-MM-JJ) pour limiter la période. Sans eux, tout le suivi est pris en compte.
"""
import datetime as dt
import io

from flask import Blueprint, request, send_file, session

from .. import clock, report
from ..auth import admin
from ..ctx import db
from ..exc import ValidationError
from ..notes import TUNIS

bp = Blueprint("report", __name__)


def _date(name):
    v = (request.args.get(name) or "").strip()
    if not v:
        return None
    try:
        return dt.date.fromisoformat(v)
    except ValueError:
        raise ValidationError(f"Date invalide : « {name} » doit être au format AAAA-MM-JJ")


def _day(v):
    return v.date() if isinstance(v, dt.datetime) else v if isinstance(v, dt.date) else None


@bp.get("/api/report/pdf")
@admin
def report_pdf():
    du, au = _date("du"), _date("au")
    if du and au and du > au:
        raise ValidationError("La date de début doit précéder la date de fin")
    if du and au and (au - du).days > report.MAX_SPAN_DAYS:
        raise ValidationError("Période trop longue (10 ans maximum)")
    now = dt.datetime.fromtimestamp(clock.now(), TUNIS)

    rows = []
    for r in db.suivi.find({}, {"date_jour": 1, "Delegation": 1, "nbre_Entretien": 1}):
        d = _day(r.get("date_jour"))
        if d is not None and isinstance(r.get("nbre_Entretien"), (int, float)) and r.get("Delegation"):
            rows.append((d, str(r["Delegation"]), int(r["nbre_Entretien"])))

    # prévu par délégation = somme des `expl` des ZDA de ses secteurs (même règle que le tableau de bord)
    noms = {d["code"]: d["nom"] for d in db.delegations.find({})}
    deleg_du_secteur = {s["code"]: noms.get(s.get("deleg")) for s in db.sectors.find({})}
    prevus = {}
    for z in db.zda.find({}, {"sect": 1, "expl": 1}):
        g = deleg_du_secteur.get(z.get("sect"))
        if g:
            prevus[g] = prevus.get(g, 0) + (int(z.get("expl") or 0))

    a = report.analyse(rows, list(noms.values()), prevus, du, au, now.date())
    data = report.build(a, session.get("name") or "", now)
    return send_file(io.BytesIO(data), mimetype="application/pdf", as_attachment=True, download_name=f"rapport_avancement_{now:%Y-%m-%d}.pdf")
