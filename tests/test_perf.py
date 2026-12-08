"""Tests des optimisations : révision en mémoire, saisie groupée par lots, cache de la cartographie.

Réutilise les outils de test_app.py (Base, seed, ENV) sans modifier ce fichier.
Lancer :  python -m unittest discover -s tests -t .
"""
from unittest import mock

from rga import create_app, rev
from tests.test_app import Base

ROW = {"date_jour": "2026-11-02", "Delegation": "Nabeul", "ZDA": 101, "Interviewer": "Enq1", "nbre_Entretien": 3}


def spy(cls, name, calls, when=lambda *a, **k: True):
    """Remplace `cls.name` par un espion qui compte les appels (et appelle l'original)."""
    real = getattr(cls, name)

    def wrapper(self, *a, **k):
        if when(self, *a, **k):
            calls.append((a, k))
        return real(self, *a, **k)
    return mock.patch.object(cls, name, wrapper)


class RevisionCacheTests(Base):
    """`rev.current()` : lue en mémoire (TTL), invalidée par chaque écriture du processus."""

    def spy_rev_reads(self):
        calls = []
        return spy(type(self.db.meta), "find_one", calls, lambda coll, flt=None, *a, **k: flt == {"_id": "rev"}), calls

    def changes(self):
        r = self.c.get("/api/changes")
        self.assertEqual(r.status_code, 200)
        return r.get_json()["rev"]

    def test_polling_reads_mongodb_once_within_the_ttl(self):
        self.login()
        patch, calls = self.spy_rev_reads()
        with patch:
            for _ in range(6):
                self.changes()
        self.assertEqual(len(calls), 1)

    def test_own_write_is_visible_immediately(self):
        self.login()
        patch, calls = self.spy_rev_reads()
        with patch:
            r0 = self.changes()
            self.assertEqual(self.changes(), r0)
            self.assertEqual(len(calls), 1)
            self.assertEqual(self.c.post("/api/suivi", json=ROW).status_code, 200)
            self.assertGreater(self.changes(), r0)   # pas d'attente du TTL
            self.assertEqual(len(calls), 2)           # une seule relecture, provoquée par l'écriture

    def test_write_made_elsewhere_is_seen_after_the_ttl(self):
        self.login()
        r0 = self.changes()
        self.db.meta.update_one({"_id": "rev"}, {"$set": {"n": r0 + 50}}, upsert=True)   # autre processus / modification à la main
        self.assertEqual(self.changes(), r0)                                             # encore dans le TTL
        with mock.patch.object(rev, "TTL", 0):                                           # TTL écoulé
            self.assertEqual(self.changes(), r0 + 50)

    def test_a_read_that_raced_with_a_write_is_not_memorised(self):
        """Une lecture lancée avant une écriture ne doit pas écraser l'invalidation faite par cette écriture."""
        cls = type(self.db.meta)
        real = cls.find_one

        def racing(coll, flt=None, *a, **k):
            out = real(coll, flt, *a, **k)   # lit l'ancienne valeur…
            rev.bump()                        # …une écriture passe avant que la lecture soit mémorisée
            return out
        with self.app.app_context():
            with mock.patch.object(cls, "find_one", racing):
                self.assertEqual(rev.current(), 0)   # l'appelant reçoit l'ancienne valeur (légitime)
            self.assertEqual(rev.current(), 1)       # mais elle n'a pas été mémorisée

    def test_each_application_has_its_own_state(self):
        self.login()
        self.assertEqual(self.changes(), 0)
        app2 = create_app(dict(self.env), dotenv=False)   # le même processus peut héberger plusieurs applications (c'est le cas des tests)
        with app2.app_context():
            self.assertEqual(rev.current(), 0)
            rev.bump()
            self.assertEqual(rev.current(), 1)
        self.assertEqual(self.changes(), 0)   # la première application n'a rien vu
