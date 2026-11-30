"""Validation et conversion des lignes `suivi` / `affectation`."""
import datetime as dt

from .ctx import db

SHEETS = {   # nom de collection -> colonnes (même ordre que l'ancien Excel)
    "suivi": dict(cols=["date_jour", "Delegation", "ZDA", "Interviewer", "nbre_Entretien"]),
    "affectation": dict(cols=["Jour", "Delegation", "Secteur", "ZDA", "Supervisor"]),
}


def clean(name, d):
    cols = SHEETS[name]["cols"]
    try:
        vals = [dt.date.fromisoformat(str(d[cols[0]])[:10])]
        vals += [str(d[cols[1]]).strip()]
        if name == "suivi":
            vals += [int(d["ZDA"]), str(d["Interviewer"]).strip(), int(d["nbre_Entretien"])]
            if not 0 <= vals[4] <= 10000:
                raise ValueError
        else:
            vals += [str(d["Secteur"]).strip(), int(d["ZDA"]), str(d["Supervisor"]).strip()]
        if not 0 <= vals[3 if name == "affectation" else 2] <= 10**9:
            raise ValueError
    except (KeyError, ValueError, TypeError, OverflowError):
        raise ValueError("Champs invalides ou manquants")
    if any(v in ("", None) for v in vals):
        raise ValueError("Tous les champs sont obligatoires")
    if any(isinstance(v, str) and len(v) > 100 for v in vals):
        raise ValueError("Valeur trop longue")
    # la délégation doit exister dans le référentiel (empêche l'injection de HTML / formules Excel)
    if not db.delegations.count_documents({"nom": vals[1]}, limit=1):
        raise ValueError("Délégation inconnue")
    return vals


def check_suivi(v, only=None):
    """Vérifie que la ZDA est affectée (au superviseur `only` s'il est donné) et que l'enquêteur lui appartient."""
    sups = set(db.affectation.distinct("Supervisor", {"ZDA": v[2]}))
    if only:
        sups &= {only}
    if not sups:
        raise ValueError("Cette ZDA ne figure pas dans la liste de vos affectations" if only
                         else "Cette ZDA ne figure pas dans la liste des affectations")
    codes = [x["code"] for x in db.supervisors.find({"nom": {"$in": list(sups)}}, {"code": 1})]
    if not db.interviewers.count_documents({"code_s": {"$in": codes}, "nom": v[3]}, limit=1):
        raise ValueError("Cet enquêteur n’appartient pas au superviseur affecté à cette ZDA")


def to_doc(name, vals):
    cols = SHEETS[name]["cols"]
    doc = dict(zip(cols, vals))
    d = doc[cols[0]]
    doc[cols[0]] = dt.datetime(d.year, d.month, d.day)   # date BSON (minuit UTC)
    return doc
