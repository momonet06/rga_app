"""Connexion MongoDB et index."""
from pymongo import MongoClient
from pymongo.collation import Collation
from pymongo.errors import PyMongoError

CI = Collation(locale="en", strength=2)   # comparaison insensible à la casse


def ensure_indexes(db):
    db.users.create_index("code", unique=True)
    db.supervisors.create_index("code", unique=True)
    db.suivi.create_index("ZDA")
    db.affectation.create_index("ZDA")
    db.affectation.create_index("Supervisor")
    db.interviewers.create_index("code_s")


def init_db(app, settings):
    client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=5000)
    database = client[settings.mongo_db]
    app.extensions["rga.db"] = database
    try:
        ensure_indexes(database)
    except PyMongoError as e:
        app.logger.warning("MongoDB injoignable au demarrage : %s", e)
