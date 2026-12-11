"""Contrôle d'intégrité des données (lecture seule). Usage : python scripts/check_integrity.py"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pymongo import MongoClient  # noqa: E402

from rga import clock, integrity  # noqa: E402
from rga.config import Settings  # noqa: E402
from rga.notes import TUNIS  # noqa: E402


def main():
    s = Settings(dict(os.environ, DEV="1"))   # DEV=1 : on n'exige pas APP_PASSWORD / SECRET_KEY pour un simple contrôle
    if not s.mongo_uri or s.mongo_uri.startswith("mongodb://localhost"):
        print("MONGO_URI n'est pas défini : rien à contrôler.")
        return 2
    db = MongoClient(s.mongo_uri, serverSelectionTimeoutMS=8000)[s.mongo_db]
    today = dt.datetime.fromtimestamp(clock.now(), TUNIS).date()
    res = integrity.check(db, s.suivi_min_date, today)
    if not res:
        print("Aucune anomalie : les nouveaux contrôles de saisie n'auraient refusé aucune ligne existante.")
        return 0
    for cle, e in res.items():
        print(f"\n{cle} : {e['n']} ligne(s)")
        for ex in e["exemples"]:
            print("   ", ex)
    return 1


if __name__ == "__main__":
    sys.exit(main())
