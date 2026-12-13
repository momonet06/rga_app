"""Validation et conversion des lignes `suivi` / `affectation`."""
import datetime as dt

from . import clock
from .ctx import cfg, db
from .db import CI
from .exc import ValidationError
from .notes import TUNIS

DUP_MSG = "Une saisie existe déjà pour {} à cette date et pour cette ZDA"
DELEG_MSG = "La ZDA {} appartient à la délégation « {} »"

SHEETS = {   # nom de collection -> colonnes (même ordre que l'ancien Excel)
    "suivi": dict(cols=["date_jour", "Delegation", "ZDA", "Interviewer", "nbre_Entretien"]),
    "affectation": dict(cols=["Jour", "Delegation", "Secteur", "ZDA", "Supervisor"]),
}


def delegation_exists(nom):
    return db.delegations.count_documents({"nom": nom}, limit=1) > 0


def check_date(d):
    """Une saisie de suivi ne peut être ni future (heure de Tunis) ni antérieure au début de campagne.

    Sans ce contrôle, une faute de frappe (2062 au lieu de 2026) décale toute la fenêtre du rapport PDF et fait « disparaître » les données.
    """
    if d > dt.datetime.fromtimestamp(clock.now(), TUNIS).date():
        raise ValidationError("La date ne peut pas être dans le futur")
    if d < cfg.suivi_min_date:
        raise ValidationError(f"Date antérieure au début de la campagne ({cfg.suivi_min_date:%d/%m/%Y})")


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
    if name == "suivi":
        check_date(vals[0])
    # la délégation doit exister dans le référentiel (empêche l'injection de HTML / formules Excel)
    if not (known_delegation or delegation_exists)(vals[1]):
        raise ValidationError("Délégation inconnue")
    return vals


NOT_OWN_MSG = "Cet enquêteur n’appartient pas au superviseur affecté à cette ZDA"


def delegation_of_zda(zda):
    """Nom de la délégation d'une ZDA d'après le référentiel (zda -> secteur -> délégation) ; None si le référentiel est incomplet."""
    z = db.zda.find_one({"code": zda}, {"sect": 1})
    s = db.sectors.find_one({"code": z.get("sect")}, {"deleg": 1}) if z else None
    d = db.delegations.find_one({"code": s.get("deleg")}, {"nom": 1}) if s else None
    return d.get("nom") if d else None


def preload_zda(zs, memo):
    """Prépare `memo` pour valider un lot d'affectations : existence de chaque ZDA et sa délégation, en 3 requêtes au total
    (une par niveau du référentiel : zda, secteurs, délégations) au lieu de 3 requêtes par ZDA. Sans cela, 200 ZDA = ~1 000 allers-retours MongoDB."""
    zs = list(zs)
    zdas = {z["code"]: z.get("sect") for z in db.zda.find({"code": {"$in": zs}}, {"code": 1, "sect": 1})}
    sects = {s["code"]: s.get("deleg") for s in db.sectors.find({"code": {"$in": [v for v in set(zdas.values()) if v is not None]}}, {"code": 1, "deleg": 1})}
    noms = {x["code"]: x.get("nom") for x in db.delegations.find({"code": {"$in": [v for v in set(sects.values()) if v is not None]}}, {"code": 1, "nom": 1})}
    for z in zs:
        memo[("exists", z)] = z in zdas
        memo[("deleg", z)] = noms.get(sects.get(zdas.get(z)))


def check_delegation(deleg, zda, memo=None):
    """La délégation saisie doit être celle de la ZDA : sinon un superviseur pourrait créditer ses entretiens à une autre délégation
    (le tableau de bord et le rapport PDF regroupent par `Delegation`). Référentiel incomplet : on ne bloque pas.
    `memo` : dict partagé pour ne lire le référentiel qu'une fois par ZDA (saisies groupées)."""
    key = ("deleg", zda)
    if memo is not None and key in memo:
        attendue = memo[key]
    else:
        attendue = delegation_of_zda(zda)
        if memo is not None:
            memo[key] = attendue
    if attendue and attendue != deleg:
        raise ValidationError(DELEG_MSG.format(zda, attendue))


def check_affectation(v, memo=None):
    """Une affectation vise une ZDA du référentiel, dans la délégation de cette ZDA, pour un superviseur existant."""
    zda, deleg, sup = v[3], v[1], v[4]
    existe = memo.get(("exists", zda)) if memo is not None else None
    if existe is None:
        existe = db.zda.count_documents({"code": zda}, limit=1) > 0
        if memo is not None:
            memo[("exists", zda)] = existe
    if not existe:
        raise ValidationError(f"ZDA {zda} inconnue")
    check_delegation(deleg, zda, memo)
    key = ("sup", sup)
    if memo is not None and key in memo:
        connu = memo[key]
    else:
        connu = db.supervisors.count_documents({"nom": sup}, limit=1) > 0
        if memo is not None:
            memo[key] = connu
    if not connu:
        raise ValidationError("Superviseur inconnu")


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
    check_delegation(v[1], v[2])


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
    deleg, autorises, memo = {}, {}, {}

    def delegation_connue(nom):
        if nom not in deleg:
            deleg[nom] = delegation_exists(nom)
        return deleg[nom]

    # Passe 1 : contrôles « locaux » de chaque ligne (aucune requête redondante) -> (valeurs, message d'erreur)
    prepared = []
    for k, ligne in enumerate(lignes, 1):
        if not isinstance(ligne, dict):
            prepared.append((None, f"Ligne {k} : champs invalides ou manquants"))
            continue
        try:
            vals = clean("suivi", {"date_jour": d.get("date_jour"), "Delegation": d.get("Delegation"), "ZDA": d.get("ZDA"),
                                   "Interviewer": ligne.get("Interviewer"), "nbre_Entretien": ligne.get("nbre_Entretien")},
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
            check_delegation(vals[1], vals[2], memo)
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
