"""Notation mensuelle de l'équipe : barèmes, catégories et validation (logique pure, sans Flask ni MongoDB).

Rôles notés : superviseur, chauffeur, enquêteur (l'administrateur note, il n'est pas noté).
Superviseurs et enquêteurs sont notés sur 20 et classés par catégorie ; les chauffeurs sont notés sur 120, sans catégorie.

  superviseur / enquêteur : présence /3 + rentabilité /8 + qualité du travail /5 + samedis travaillés (1 pt par samedi, 4 pts max)
  chauffeur               : (jours travaillés dans le mois / 24) x 120, plafonné à 120 ; jours travaillés <= nombre de jours du mois

Catégories : 0 = 0 à 4 · 1 = 5 à 10 · 2 = 11 à 13 · 3 = 14 à 17 · 4 = 18 à 20.
Une note décimale reste dans la catégorie de son entier inférieur (17,5 -> catégorie 3 ; 4,5 -> catégorie 0) : on n'arrondit jamais vers le haut.
"""
import calendar
import datetime as dt
import math
import re

from .exc import ValidationError

ROLES = ("superviseur", "chauffeur", "enqueteur")
LABELS = {"superviseur": "Superviseur", "chauffeur": "Chauffeur", "enqueteur": "Enquêteur"}
PLURALS = {"superviseur": "Superviseurs", "chauffeur": "Chauffeurs", "enqueteur": "Enquêteurs"}
RATES = {"admin": ROLES, "superviseur": ("chauffeur", "enqueteur")}   # qui peut noter quels rôles

TOTAL = 20               # note maximale des superviseurs et des enquêteurs (et échelle des catégories)
TOTAL_CHAUFFEUR = 120    # note maximale des chauffeurs
BAREME = {"presence": 3, "rentabilite": 8, "qualite": 5, "samedis": 4}   # points maximum (samedis : 1 point par samedi)
SAMEDIS_MAX = 5          # un mois compte au plus 5 samedis ; seuls 4 points sont attribués
JOURS_REF = 24           # jours de travail de référence d'un mois pour les chauffeurs
JOURS_MAX = 31           # plafond absolu ; la saisie est limitée au nombre de jours du mois noté (days_in_month)
CATEGORIES = ((0, 0, 4), (1, 5, 10), (2, 11, 13), (3, 14, 17), (4, 18, 20))   # (numéro, de, à)

TUNIS = dt.timezone(dt.timedelta(hours=1))   # Africa/Tunis : UTC+1 toute l'année
MOIS = ("Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre")


def categorie(total):
    """Catégorie d'une note sur 20 (superviseurs et enquêteurs uniquement)."""
    for num, lo, _ in reversed(CATEGORIES):
        if total >= lo:
            return num
    return 0


def month_now(epoch):
    return dt.datetime.fromtimestamp(epoch, TUNIS).strftime("%Y-%m")


def days_in_month(mois):
    """Nombre de jours du mois « AAAA-MM » (28 à 31, années bissextiles comprises)."""
    y, m = mois.split("-")
    return calendar.monthrange(int(y), int(m))[1]


def month_label(mois):
    y, m = mois.split("-")
    return f"{MOIS[int(m) - 1]} {y}"


def clean_month(v):
    s = str(v or "").strip()
    if not re.fullmatch(r"(20\d\d|21\d\d)-(0[1-9]|1[0-2])", s):
        raise ValidationError("Mois invalide (format AAAA-MM)")
    return s


def check_not_future(mois, now_month):
    if mois > now_month:   # « AAAA-MM » se compare comme du texte
        raise ValidationError("Impossible de noter un mois qui n’a pas encore commencé")


def _num(v, label, hi, integer=False):
    if v is None or isinstance(v, bool) or str(v).strip() == "":
        raise ValidationError(f"{label} : valeur obligatoire")
    try:
        x = float(str(v).strip().replace(",", "."))
    except ValueError:
        raise ValidationError(f"{label} : nombre invalide")
    if not math.isfinite(x):
        raise ValidationError(f"{label} : nombre invalide")
    if integer and x != int(x):
        raise ValidationError(f"{label} : nombre entier requis")
    if not 0 <= x <= hi:
        raise ValidationError(f"{label} : doit être compris entre 0 et {hi}")
    return int(x) if integer else round(x, 2)


def total_equipe(presence, rentabilite, qualite, samedis):
    """Note sur 20 d'un superviseur ou d'un enquêteur (samedis : nombre de samedis travaillés)."""
    return round(presence + rentabilite + qualite + min(samedis, BAREME["samedis"]), 2)


def total_chauffeur(jours):
    return round(min(TOTAL_CHAUFFEUR, jours / JOURS_REF * TOTAL_CHAUFFEUR), 2)


def clean_note(role, d, mois=None):
    """Valide la saisie et renvoie les champs à enregistrer, avec le total (et la catégorie, sauf chauffeurs) calculés ici (jamais fournis par le client).
    `mois` (AAAA-MM) limite les jours travaillés d'un chauffeur au nombre de jours de ce mois."""
    if role == "chauffeur":
        out = {"jours": _num(d.get("jours"), "Jours travaillés", days_in_month(mois) if mois else JOURS_MAX, integer=True)}
        out["total"] = total_chauffeur(out["jours"])
    else:
        out = {"presence": _num(d.get("presence"), "Présence", BAREME["presence"]),
               "rentabilite": _num(d.get("rentabilite"), "Rentabilité", BAREME["rentabilite"]),
               "qualite": _num(d.get("qualite"), "Qualité du travail", BAREME["qualite"]),
               "samedis": _num(d.get("samedis"), "Samedis travaillés", SAMEDIS_MAX, integer=True)}
        out["total"] = total_equipe(out["presence"], out["rentabilite"], out["qualite"], out["samedis"])
        out["categorie"] = categorie(out["total"])
    return out
