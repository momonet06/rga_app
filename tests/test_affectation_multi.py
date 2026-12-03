"""Tests de l'affectation de plusieurs ZDA en une saisie (POST /api/affectation/multi).

Réutilise les outils de test_app.py (Base, seed, ENV) sans modifier ce fichier.
Lancer :  python -m unittest discover -s tests -t .
"""
import re

from tests.test_app import Base


class AffectationMultiTests(Base):
    """Affectation de plusieurs ZDA d'un secteur en une seule saisie (administrateur, tout ou rien)."""

    def setUp(self):
        super().setUp()
        self.db.zda.insert_one({"sect": "S1", "code": 103, "expl": 20})
        self.db.zda.insert_one({"sect": "S1", "code": 104, "expl": 10})

    def body(self, zda, **kw):
        return {"Jour": "2026-11-05", "Delegation": "Nabeul", "Secteur": "Secteur 1", "Supervisor": "Ali", "zda": zda, **kw}

    def n(self):
        return self.db.affectation.count_documents({})

    def test_one_row_per_zda_and_revision_changes(self):
        self.login()
        n0, r0 = self.n(), self.c.get("/api/changes").get_json()["rev"]
        r = self.c.post("/api/affectation/multi", json=self.body([103, "104"]))
        self.assertEqual((r.status_code, r.get_json()), (200, {"ok": True, "n": 2}))
        self.assertEqual(self.n(), n0 + 2)
        rows = [x for x in self.c.get("/api/data").get_json()["affectation"] if x["ZDA"] in (103, 104)]
        self.assertEqual(sorted((x["ZDA"], x["Supervisor"], x["Secteur"], x["Jour"]) for x in rows),
                         [(103, "Ali", "Secteur 1", "2026-11-05"), (104, "Ali", "Secteur 1", "2026-11-05")])
        self.assertGreater(self.c.get("/api/changes").get_json()["rev"], r0)

    def test_supervisor_cannot_use_it(self):
        self.login(login="S01", pw="passe-ali-123")
        n0 = self.n()
        self.assertEqual(self.c.post("/api/affectation/multi", json=self.body([103])).status_code, 403)
        self.assertEqual(self.n(), n0)

    def test_requires_login(self):
        self.assertEqual(self.c.post("/api/affectation/multi", json=self.body([103])).status_code, 401)

    def test_all_or_nothing(self):
        self.login()
        n0 = self.n()
        for z in ([], None, "103", [103, 999], [103, 103], [103, "abc"], [103, None], list(range(201))):
            r = self.c.post("/api/affectation/multi", json=self.body(z))
            self.assertEqual(r.status_code, 400, z)
        self.assertEqual(self.c.post("/api/affectation/multi", json=self.body([103], Delegation="Inconnue")).status_code, 400)
        self.assertEqual(self.c.post("/api/affectation/multi", json=self.body([103], Supervisor="")).status_code, 400)
        self.assertEqual(self.n(), n0)   # aucune écriture partielle

    def test_single_add_still_works(self):
        self.login()
        row = {"Jour": "2026-11-05", "Delegation": "Nabeul", "Secteur": "Secteur 1", "ZDA": 103, "Supervisor": "Ali"}
        self.assertEqual(self.c.post("/api/affectation", json=row).status_code, 200)

    def test_form_markup_is_wired(self):
        js = self.c.get(re.search(r'src="(/static/js/tables\.js[^"]*)"', self.c.get("/").get_data(as_text=True)).group(1)).get_data(as_text=True)
        self.assertIn("/api/affectation/multi", js)
        self.assertIn('id=zbox', js)
