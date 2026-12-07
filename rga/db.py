"""Connexion MongoDB et index."""
import logging

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.collation import Collation
from pymongo.errors import PyMongoError

log = logging.getLogger(__name__)

CI = Collation(locale="en", strength=2)   # comparaison insensible à la casse


def ensure_indexes(db):
    db.users.create_index("code", unique=True)
    db.supervisors.create_index("code", unique=True)
    db.observers.create_index("code", unique=True)   # comptes en lecture seule (O01, O02…) ; leurs mots de passe sont dans `users`, comme ceux des superviseurs
    db.suivi.create_index("ZDA")
    db.affectation.create_index("ZDA")
    db.affectation.create_index("Supervisor")
    db.interviewers.create_index("code_s")
    # Notation mensuelle : chauffeurs (référentiel) et notes (une par personne, rôle et mois)
    db.drivers.create_index("code", unique=True)
    db.notes.create_index([("mois", ASCENDING), ("role", ASCENDING), ("cle", ASCENDING)], unique=True, name="uniq_note_mois_role_cle")
    # Historique des notes (journal en ajout seul : une entrée par création, modification ou suppression)
    db.notes_history.create_index([("mois", ASCENDING), ("role", ASCENDING), ("cle", ASCENDING), ("changedAt", DESCENDING)], name="idx_notes_history")
    # Filet de sécurité contre les doublons (saisies simultanées) : une seule ligne par date + ZDA + enquêteur.
    # Séparé des autres index : s'il existe déjà des doublons en base, il ne peut pas être créé ; la vérification
    # applicative (validation.check_unique_suivi) continue alors de s'appliquer et un avertissement est journalisé.
    try:
        db.suivi.create_index([("date_jour", ASCENDING), ("ZDA", ASCENDING), ("Interviewer", ASCENDING)],
                              unique=True, collation=CI, name="uniq_suivi_date_zda_enqueteur")
    except PyMongoError as e:
        log.warning("Index d'unicite du suivi non cree (doublons existants ?) : %s", e)


def init_db(app, settings):
    client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=5000)
    database = client[settings.mongo_db]
    app.extensions["rga.db"] = database
    try:
        ensure_indexes(database)
    except PyMongoError as e:
        app.logger.warning("Base de donnée injoignable au demarrage : %s", e)
