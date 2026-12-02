"""Numéro de révision des données.

Incrémenté à chaque écriture (ajout, modification, suppression). Le navigateur l'interroge toutes les quelques secondes
(`/api/changes`) : s'il a changé, il recharge les données. Stocké dans MongoDB (collection `meta`) : valable même avec
plusieurs processus ou après un redémarrage.
"""
from .ctx import db


def current():
    d = db.meta.find_one({"_id": "rev"})
    return int(d["n"]) if d else 0


def bump():
    db.meta.update_one({"_id": "rev"}, {"$inc": {"n": 1}}, upsert=True)
