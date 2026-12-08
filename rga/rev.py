"""Numéro de révision des données.

Incrémenté à chaque écriture (ajout, modification, suppression). Le navigateur l'interroge toutes les quelques secondes
(`/api/changes`) : s'il a changé, il recharge les données. Stocké dans MongoDB (collection `meta`) : valable même avec
plusieurs processus ou après un redémarrage.

Lecture en mémoire : sans cela, chaque onglet ouvert coûterait une requête MongoDB toutes les 5 s rien que pour apprendre
que rien n'a changé. La valeur lue est donc gardée `TTL` secondes dans le processus ; `bump()` l'invalide aussitôt, si bien
qu'une écriture faite par ce processus est vue immédiatement (y compris par l'auteur de l'écriture). Une écriture faite par
un autre processus ou à la main dans MongoDB est vue au plus tard après `TTL` secondes.
"""
import threading
import time

from flask import current_app

from .ctx import db

TTL = 3.0   # secondes : retard maximal pour une écriture venue d'un autre processus
_KEY = "rga.rev"


class _State:
    def __init__(self):
        self.lock = threading.Lock()
        self.n = None    # dernière valeur lue (None : à relire)
        self.at = 0.0    # instant de cette lecture (time.monotonic)
        self.gen = 0     # incrémenté par bump() : une lecture lancée avant une écriture ne doit pas écraser l'invalidation


def _state():
    ext = current_app.extensions   # un état par application (et non par module) : les tests créent plusieurs applications
    return ext.get(_KEY) or ext.setdefault(_KEY, _State())


def current():
    st = _state()
    with st.lock:
        if st.n is not None and time.monotonic() - st.at < TTL:
            return st.n
        gen = st.gen
    d = db.meta.find_one({"_id": "rev"})   # hors verrou : un accès MongoDB lent ne bloque pas les autres threads
    n = int(d["n"]) if d else 0
    with st.lock:
        if st.gen == gen:   # aucune écriture pendant la lecture : on peut mémoriser
            st.n, st.at = n, time.monotonic()
    return n


def bump():
    db.meta.update_one({"_id": "rev"}, {"$inc": {"n": 1}}, upsert=True)
    st = _state()
    with st.lock:
        st.gen += 1
        st.n = None
