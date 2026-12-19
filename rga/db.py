"""Connexion MongoDB et index."""
import logging
import threading
import time

from flask import request
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.collation import Collation
from pymongo.errors import ConnectionFailure, PyMongoError

log = logging.getLogger(__name__)

CI = Collation(locale="en", strength=2)   # comparaison insensible à la casse


def ensure_indexes(db):
    db.users.create_index("code", unique=True)
    db.supervisors.create_index("code", unique=True)
    db.observers.create_index("code", unique=True)   # comptes en lecture seule (O01, O02…) ; leurs mots de passe sont dans `users`, comme ceux des superviseurs
    # Référentiel : recherché par code à chaque saisie de suivi, chaque affectation et chaque carte. Index NON uniques : un doublon historique
    # dans le référentiel ferait échouer un index unique et bloquerait la création de tous les index suivants.
    db.zda.create_index("code")
    db.sectors.create_index("code")
    db.suivi.create_index("ZDA")
    db.affectation.create_index("ZDA")
    db.affectation.create_index("Supervisor")
    db.interviewers.create_index("code_s")
    # Notation mensuelle : chauffeurs (référentiel) et notes (une par personne, rôle et mois)
    db.drivers.create_index("code", unique=True)
    db.notes.create_index([("mois", ASCENDING), ("role", ASCENDING), ("cle", ASCENDING)], unique=True, name="uniq_note_mois_role_cle")
    # Historique des notes (journal en ajout seul : une entrée par création, modification ou suppression)
    db.notes_history.create_index([("mois", ASCENDING), ("role", ASCENDING), ("cle", ASCENDING), ("changedAt", DESCENDING)], name="idx_notes_history")
    # Piste d'audit des saisies (ajout seul) : consultation par ligne et par auteur, du plus récent au plus ancien
    db.audit.create_index([("ref", ASCENDING), ("_id", DESCENDING)], name="idx_audit_ref")
    db.audit.create_index([("actor", ASCENDING), ("_id", DESCENDING)], name="idx_audit_actor")
    db.audit.create_index([("action", ASCENDING), ("_id", DESCENDING)], name="idx_audit_action")   # filtres du Journal : une entrée rare (suppression)
    db.audit.create_index([("sheet", ASCENDING), ("_id", DESCENDING)], name="idx_audit_sheet")     # ne doit pas obliger à parcourir tout l'historique
    # Filet de sécurité contre les doublons (saisies simultanées) : une seule ligne par date + ZDA + enquêteur.
    # Séparé des autres index : s'il existe déjà des doublons en base, il ne peut pas être créé ; la vérification
    # applicative (validation.check_unique_suivi) continue alors de s'appliquer et un avertissement est journalisé.
    try:
        db.suivi.create_index([("date_jour", ASCENDING), ("ZDA", ASCENDING), ("Interviewer", ASCENDING)],
                              unique=True, collation=CI, name="uniq_suivi_date_zda_enqueteur")
    except ConnectionFailure:
        raise   # coupure réseau : pas une question de doublons, l'index sera recréé à la prochaine tentative (try_indexes)
    except PyMongoError as e:
        log.warning("Index d'unicite du suivi non cree (doublons existants ?) : %s", e)


INDEX_RETRY_SECONDS = 60   # délai entre deux tentatives tant que les index n'ont pas pu être créés


def try_indexes(app):
    """Crée les index si ce n'est pas encore fait (sans effet ensuite). Un échec est réessayé au plus toutes les INDEX_RETRY_SECONDS.

    Avant, la création n'était tentée qu'au démarrage : si MongoDB était injoignable à ce moment-là (redémarrage d'Atlas, réseau),
    l'index d'unicité du suivi — le filet contre les saisies simultanées en double — restait absent jusqu'au prochain redémarrage.
    """
    st = app.extensions["rga.indexes"]
    if st["ok"]:
        return
    now = time.monotonic()
    if now < st["next"] or not st["lock"].acquire(blocking=False):
        return
    try:
        ensure_indexes(app.extensions["rga.db"])
        st["ok"] = True
    except PyMongoError as e:
        st["next"] = now + INDEX_RETRY_SECONDS
        app.logger.warning("Index MongoDB non créés, nouvelle tentative dans %d s : %s", INDEX_RETRY_SECONDS, e)
    finally:
        st["lock"].release()


def init_db(app, settings):
    client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=5000)
    app.extensions["rga.db"] = client[settings.mongo_db]
    app.extensions["rga.indexes"] = {"ok": False, "next": 0.0, "lock": threading.Lock()}
    try_indexes(app)

    @app.before_request
    def retry_indexes():
        # seulement pour l'API (jamais pour /healthz ni les fichiers statiques : un blocage de quelques secondes y serait pénalisant)
        if request.path.startswith("/api/"):
            try_indexes(app)
