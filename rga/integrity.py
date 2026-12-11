"""Contrôle d'intégrité des données existantes (LECTURE SEULE) : mêmes règles que les validations de saisie.

Sert à mesurer, avant un déploiement, ce que les contrôles de cohérence (date, délégation de la ZDA, affectation) refuseraient
parmi les lignes déjà en base, et à repérer les lignes à corriger. Aucune écriture, aucune suppression.
Usage : `python scripts/check_integrity.py` (MONGO_URI et MONGO_DB dans l'environnement ou dans .env).
"""
import datetime as dt

EXEMPLES = 10   # nombre maximal d'exemples listés par anomalie (le compte, lui, est exact)


def _day(v):
    return v.date() if isinstance(v, dt.datetime) else v if isinstance(v, dt.date) else None


def check(db, min_date, today):
    """Renvoie {anomalie: {"n": nombre, "exemples": [...]}} ; une anomalie sans occurrence n'apparaît pas."""
    noms = {d["code"]: d.get("nom") for d in db.delegations.find({}, {"code": 1, "nom": 1})}
    deleg_du_secteur = {s["code"]: noms.get(s.get("deleg")) for s in db.sectors.find({}, {"code": 1, "deleg": 1})}
    deleg_de_la_zda = {z["code"]: deleg_du_secteur.get(z.get("sect")) for z in db.zda.find({}, {"code": 1, "sect": 1})}
    superviseurs = {s.get("nom") for s in db.supervisors.find({}, {"nom": 1})}

    out = {}

    def noter(cle, exemple):
        e = out.setdefault(cle, {"n": 0, "exemples": []})
        e["n"] += 1
        if len(e["exemples"]) < EXEMPLES:
            e["exemples"].append(exemple)

    for r in db.suivi.find({}, {"date_jour": 1, "Delegation": 1, "ZDA": 1, "Interviewer": 1}):
        ref = {"id": str(r["_id"]), "ZDA": r.get("ZDA"), "Delegation": r.get("Delegation"), "date": str(_day(r.get("date_jour")))}
        d = _day(r.get("date_jour"))
        if d is None or d > today or d < min_date:
            noter("suivi_date_hors_campagne", ref)
        attendue = deleg_de_la_zda.get(r.get("ZDA"))
        if attendue and attendue != r.get("Delegation"):
            noter("suivi_delegation_incoherente", {**ref, "attendue": attendue})
    for r in db.affectation.find({}, {"Delegation": 1, "ZDA": 1, "Supervisor": 1}):
        ref = {"id": str(r["_id"]), "ZDA": r.get("ZDA"), "Delegation": r.get("Delegation"), "Supervisor": r.get("Supervisor")}
        if r.get("ZDA") not in deleg_de_la_zda:
            noter("affectation_zda_inconnue", ref)
        elif deleg_de_la_zda[r["ZDA"]] and deleg_de_la_zda[r["ZDA"]] != r.get("Delegation"):
            noter("affectation_delegation_incoherente", {**ref, "attendue": deleg_de_la_zda[r["ZDA"]]})
        if r.get("Supervisor") not in superviseurs:
            noter("affectation_superviseur_inconnu", ref)
    return out
