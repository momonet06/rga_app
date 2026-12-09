"""Tests des optimisations : révision en mémoire, saisie groupée par lots, cache de la cartographie.

Réutilise les outils de test_app.py (Base, seed, ENV) sans modifier ce fichier.
Lancer :  python -m unittest discover -s tests -t .
"""
import datetime as dt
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


class MultiEntryBatchTests(Base):
    """`POST /api/suivi/multi` : nombre de lectures indépendant du nombre de lignes, mêmes erreurs qu'avant."""

    def setUp(self):
        super().setUp()
        for i in range(3, 33):   # Enq3 … Enq32, tous rattachés au superviseur S01
            self.db.interviewers.insert_one({"code_s": "S01", "code": f"E{i}", "nom": f"Enq{i}"})
        self.sup = self.app.test_client()
        self.login(self.sup, login="S01", pw="passe-ali-123")

    def post(self, lignes, jour="2026-11-02", zda=101, deleg="Nabeul"):
        return self.sup.post("/api/suivi/multi", json={"date_jour": jour, "Delegation": deleg, "ZDA": zda, "lignes": lignes})

    @staticmethod
    def lines(*noms):
        return [{"Interviewer": n, "nbre_Entretien": 1} for n in noms]

    def error(self, r):
        self.assertEqual(r.status_code, 400)
        return r.get_json()["error"]

    def reads(self, lignes, jour):
        calls = []
        cls = type(self.db.suivi)
        with spy(cls, "count_documents", calls), spy(cls, "find", calls), spy(cls, "find_one", calls), spy(cls, "distinct", calls):
            r = self.post(lignes, jour=jour)
        self.assertEqual(r.status_code, 200, r.get_json())
        return len(calls)

    def test_number_of_reads_does_not_depend_on_the_number_of_lines(self):
        petit = self.reads(self.lines("Enq1", "Enq3"), "2026-11-02")
        grand = self.reads(self.lines("Enq1", *[f"Enq{i}" for i in range(3, 33)]), "2026-11-03")
        self.assertEqual(petit, grand)
        self.assertLessEqual(grand, 12)   # contre plus de 150 lectures avec une validation ligne par ligne
        self.assertEqual(self.db.suivi.count_documents({}), 2 + 31)

    def test_first_error_in_line_order_wins(self):
        self.assertEqual(self.post(self.lines("Enq3")).status_code, 200)
        # ligne 1 = saisie déjà existante, ligne 2 = valeur invalide : c'est la ligne 1 qui est signalée
        e = self.error(self.post([{"Interviewer": "Enq3", "nbre_Entretien": 1}, {"Interviewer": "Enq1", "nbre_Entretien": -1}]))
        self.assertTrue(e.startswith("Ligne 1 :") and "existe déjà" in e, e)
        # ligne 2 = valeur invalide, ligne 3 = saisie déjà existante : c'est la ligne 2
        e = self.error(self.post([{"Interviewer": "Enq1", "nbre_Entretien": 1}, {"Interviewer": "Enq4", "nbre_Entretien": -1},
                                  {"Interviewer": "Enq3", "nbre_Entretien": 1}]))
        self.assertTrue(e.startswith("Ligne 2 :"), e)
        self.assertEqual(self.db.suivi.count_documents({}), 1)

    def test_existing_entry_is_found_whatever_the_case(self):
        """L'unicité (date, ZDA, enquêteur) ignore la casse, comme l'index unique : une saisie enregistrée en « enq3 » bloque « Enq3 »."""
        self.db.suivi.insert_one({"date_jour": dt.datetime(2026, 11, 2), "Delegation": "Nabeul", "ZDA": 101,
                                  "Interviewer": "enq3", "nbre_Entretien": 1})
        e = self.error(self.post(self.lines("Enq1", "Enq3")))
        self.assertTrue(e.startswith("Ligne 2 :") and "existe déjà" in e, e)
        self.assertEqual(self.db.suivi.count_documents({}), 1)

    def test_in_batch_duplicate_and_foreign_interviewer(self):
        self.assertTrue(self.error(self.post(self.lines("Enq1", "Enq3", "Enq3"))).startswith("Ligne 3 : enquêteur en double"))
        self.assertTrue(self.error(self.post(self.lines("Enq1", "Enq2"))).startswith("Ligne 2 :"))   # Enq2 = autre superviseur
        self.assertTrue(self.error(self.post(self.lines("Enq1", "enq3"))).startswith("Ligne 2 :"))   # le nom doit être exact (comme avant)

    def test_unknown_delegation_unassigned_zda_and_malformed_line(self):
        self.assertEqual(self.error(self.post(self.lines("Enq1"), deleg="Inconnue")), "Ligne 1 : Délégation inconnue")
        e = self.error(self.post(self.lines("Enq1", "Enq3"), zda=102))
        self.assertEqual(e, "Ligne 1 : Cette ZDA ne figure pas dans la liste de vos affectations")
        self.assertEqual(self.error(self.post([{"Interviewer": "Enq1", "nbre_Entretien": 1}, "x"])), "Ligne 2 : champs invalides ou manquants")
        self.assertEqual(self.db.suivi.count_documents({}), 0)

    def test_administrator_is_not_limited_to_one_supervisor(self):
        adm = self.app.test_client()
        self.login(adm)
        r = adm.post("/api/suivi/multi", json={"date_jour": "2026-11-02", "Delegation": "Nabeul", "ZDA": 102, "lignes": self.lines("Enq2")})
        self.assertEqual(r.status_code, 200)
        r = adm.post("/api/suivi/multi", json={"date_jour": "2026-11-03", "Delegation": "Nabeul", "ZDA": 102, "lignes": self.lines("Enq1")})
        self.assertEqual(r.status_code, 400)   # Enq1 n'appartient pas au superviseur affecté à la ZDA 102
