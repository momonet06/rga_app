"""Validation et conversion des lignes `suivi` / `affectation`."""
import datetime as dt

from .ctx import db
from .db import CI
from .exc import ValidationError

DUP_MSG = "Une saisie existe déjà pour {} à cette date et pour cette ZDA"

SHEETS = {   # nom de collection -> colonnes (même ordre que l'ancien Excel)
    "suivi": dict(cols=["date_jour", "Delegation", "ZDA", "Interviewer", "nbre_Entretien"]),
    "affectation": dict(cols=["Jour", "Delegation", "Secteur", "ZDA", "Supervisor"]),
}


def delegation_exists(nom):
    return db.delegations.count_documents({"nom": nom}, limit=1) > 0


def clean(name, d, known_delegation=None):
    """Valide et convertit une ligne. `known_delegation(nom)` remplace la requête sur `delegations` (saisie groupée : une seule requête)."""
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
        raise ValidationError("Champs invalides ou manquants")
    if any(v in ("", None) for v in vals):
        raise ValidationError("Tous les champs sont obligatoires")
    if any(isinstance(v, str) and len(v) > 100 for v in vals):
        raise ValidationError("Valeur trop longue")
    # la délégation doit exister dans le référentiel (empêche l'injection de HTML / formules Excel)
    if not (known_delegation or delegation_exists)(vals[1]):
        raise ValidationError("Délégation inconnue")
    return vals


NOT_OWN_MSG = "Cet enquêteur n’appartient pas au superviseur affecté à cette ZDA"


def _supervisor_codes(zda, only=None):
    """Codes des superviseurs auxquels la ZDA est affectée (au seul superviseur `only` s'il est donné)."""
    sups = set(db.affectation.distinct("Supervisor", {"ZDA": zda}))
    if only:
        sups &= {only}
    if not sups:
        raise ValidationError("Cette ZDA ne figure pas dans la liste de vos affectations" if only
                              else "Cette ZDA ne figure pas dans la liste des affectations")
    return [x["code"] for x in db.supervisors.find({"nom": {"$in": list(sups)}}, {"code": 1})]


def check_suivi(v, only=None):
    """Vérifie que la ZDA est affectée (au superviseur `only` s'il est donné) et que l'enquêteur lui appartient."""
    codes = _supervisor_codes(v[2], only)
    if not db.interviewers.count_documents({"code_s": {"$in": codes}, "nom": v[3]}, limit=1):
        raise ValidationError(NOT_OWN_MSG)


def interviewers_allowed(zda, only=None):
    """Noms des enquêteurs autorisés sur cette ZDA : mêmes règles que `check_suivi`, lues une fois pour toute une saisie groupée."""
    codes = _supervisor_codes(zda, only)
    return {x["nom"] for x in db.interviewers.find({"code_s": {"$in": codes}}, {"nom": 1})}


def check_unique_suivi(v, exclude=None):
    """Une seule saisie par enquêteur, par date et par ZDA (nom comparé sans tenir compte de la casse).

    `exclude` : _id de la ligne en cours de modification, à ne pas compter comme doublon d'elle-même.
    """
    d = v[0]
    flt = {"date_jour": dt.datetime(d.year, d.month, d.day), "ZDA": v[2], "Interviewer": v[3]}
    if exclude is not None:
        flt["_id"] = {"$ne": exclude}
    if db.suivi.count_documents(flt, limit=1, collation=CI):
        raise ValidationError(DUP_MSG.format(v[3]))


def validate_suivi_lines(d, lignes, only=None):
    """Valide une saisie groupée (même date, délégation et ZDA pour toutes les lignes) avec un nombre FIXE de requêtes.

    Mêmes règles, mêmes messages et même ordre des erreurs que `clean` + `check_suivi` + `check_unique_suivi` appliqués ligne par
    ligne (la première erreur dans l'ordre des lignes est celle qui est levée, préfixée par « Ligne k : »), mais la délégation, les
    enquêteurs autorisés et les saisies existantes sont lus une seule fois au lieu d'une fois par ligne : 5 requêtes, que la saisie
    compte 2 ou 50 lignes. Renvoie les valeurs validées de chaque ligne ; ne modifie rien.
    """
    deleg, autorises = {}, {}

    def delegation_connue(nom):
        if nom not in deleg:
            deleg[nom] = delegation_exists(nom)
        return deleg[nom]

    # Passe 1 : contrôles « locaux » de chaque ligne (aucune requête redondante) -> (valeurs, message d'erreur)
    prepared = []
    for k, l in enumerate(lignes, 1):
        if not isinstance(l, dict):
            prepared.append((None, f"Ligne {k} : champs invalides ou manquants"))
            continue
        try:
            vals = clean("suivi", {"date_jour": d.get("date_jour"), "Delegation": d.get("Delegation"), "ZDA": d.get("ZDA"),
                                   "Interviewer": l.get("Interviewer"), "nbre_Entretien": l.get("nbre_Entretien")},
                         delegation_connue)
            if vals[2] not in autorises:
                try:
                    autorises[vals[2]] = interviewers_allowed(vals[2], only)
                except ValidationError as e:
                    autorises[vals[2]] = str(e)   # ZDA non affectée : même message pour toutes les lignes
            ok = autorises[vals[2]]
            if isinstance(ok, str):
                raise ValidationError(ok)
            if vals[3] not in ok:
                raise ValidationError(NOT_OWN_MSG)
            prepared.append((vals, None))
        except ValidationError as e:
            prepared.append((None, f"Ligne {k} : {e}"))

    # Une seule requête pour les saisies déjà enregistrées (date et ZDA communes à toutes les lignes ; nom sans tenir compte de la casse)
    valides = [v for v, err in prepared if err is None]
    existants = set()
    if valides:
        jour = valides[0][0]
        flt = {"date_jour": dt.datetime(jour.year, jour.month, jour.day), "ZDA": valides[0][2],
               "Interviewer": {"$in": [v[3] for v in valides]}}
        existants = {str(x.get("Interviewer", "")).lower() for x in db.suivi.find(flt, {"Interviewer": 1}, collation=CI)}

    # Passe 2 : dans l'ordre des lignes, la première erreur l'emporte
    out, vus = [], set()
    for k, (vals, err) in enumerate(prepared, 1):
        if err:
            raise ValidationError(err)
        nom = vals[3].lower()
        if nom in existants:
            raise ValidationError(f"Ligne {k} : " + DUP_MSG.format(vals[3]))
        if nom in vus:
            raise ValidationError(f"Ligne {k} : enquêteur en double ({vals[3]})")
        vus.add(nom)
        out.append(vals)
    return out


def to_doc(name, vals):
    cols = SHEETS[name]["cols"]
    doc = dict(zip(cols, vals))
    d = doc[cols[0]]
    doc[cols[0]] = dt.datetime(d.year, d.month, d.day)   # date BSON (minuit UTC)
    return doc
