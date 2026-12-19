"""Tests du cache du référentiel (superviseurs, enquêteurs, secteurs, délégations, ZDA) : `data_routes.read_ref`.

Réutilise les outils de test_app.py (Base) sans modifier ce fichier.
Lancer :  python -m unittest discover -s tests -t .
"""
import time
from unittest import mock

from rga.routes import data_routes
from tests.test_observer import ObservateurBase

ROW = {"date_jour": "2026-11-02", "Delegation": "Nabeul", "ZDA": 101, "Interviewer": "Enq1", "nbre_Entretien": 3}


class RefCacheTests(ObservateurBase):
    """Le référentiel complet est gardé en mémoire ; chaque rôle n'en reçoit que sa part, filtrée APRÈS lecture du cache."""

    def setUp(self):
        super().setUp()   # self.c = administrateur (connecté), self.obs = observateur
        self.db.supervisors.update_one({"code": "S01"}, {"$set": {"email": "ali@secret.test", "gsm": "20111222"}})
        self.cache = self.app.extensions["rga.ref_cache"]
        self.ali = self.app.test_client()
        self.assertEqual(self.login(self.ali, "S01", "passe-ali-123").status_code, 200)

    def data(self, c):
        r = c.get("/api/data")
        self.assertEqual(r.status_code, 200)
        return r.get_json()

    def write(self):
        """Une écriture fait changer la révision : le cache de /api/data (clé = révision) est donc contourné au prochain appel."""
        self.assertEqual(self.c.post("/api/suivi", json=dict(ROW, Interviewer="Enq1", date_jour=f"2026-11-{2 + self.n:02d}")).status_code, 200)
        self.n += 1

    n = 0

    def test_ttl_and_size(self):
        self.assertEqual((self.cache.ttl, self.cache.max_items), (data_routes.REF_TTL, 1))

    def test_reference_collections_are_read_once_not_after_every_write(self):
        self.data(self.c)   # remplit le cache
        with mock.patch.object(data_routes, "coll", wraps=data_routes.coll) as coll:
            for _ in range(3):
                self.write()
                self.data(self.c)       # /api/data reconstruit (nouvelle révision)…
                self.data(self.ali)
                self.data(self.obs)     # …pour chaque périmètre, sans relire le référentiel
        self.assertEqual(coll.call_count, 0)

    def test_first_read_queries_each_collection_once(self):
        with mock.patch.object(data_routes, "coll", wraps=data_routes.coll) as coll:
            self.data(self.c)
        self.assertEqual(sorted(c.args[0] for c in coll.call_args_list), ["delegations", "interviewers", "sectors", "supervisors", "zda"])

    def test_roles_never_see_each_others_part_even_when_the_admin_filled_the_cache(self):
        adm = self.data(self.c)   # l'administrateur remplit le cache en premier : coordonnées comprises
        self.assertEqual({s["email"] for s in adm["ref"]["supervisors"]}, {"ali@secret.test", ""})
        for _ in range(2):        # plusieurs tours : l'ordre des appels ne doit rien changer
            self.write()          # nouvelle révision : chaque périmètre est reconstruit à partir du cache du référentiel
            obs, ali = self.data(self.obs), self.data(self.ali)
            self.assertEqual(obs["ref"]["supervisors"], [{"code": "S01", "nom": "Ali"}, {"code": "S02", "nom": "Sami"}])   # sans email ni gsm
            self.assertNotIn("ali@secret.test", str(obs))
            self.assertEqual([s["code"] for s in ali["ref"]["supervisors"]], ["S01"])
            self.assertEqual([z["code"] for z in ali["ref"]["zda"]], [101])
            self.assertEqual(ali["ref"]["zda_par_deleg"], {"D1": 2})
            self.assertNotIn("Sami", str(ali))
        self.write()
        adm2 = self.data(self.c)  # et les filtres des autres n'ont rien retiré au cache
        self.assertEqual(adm2["ref"], adm["ref"])
        self.assertNotIn("zda_par_deleg", adm2["ref"])

    def test_callers_cannot_change_what_the_next_one_receives(self):
        with self.app.app_context():
            a = data_routes.read_ref()
            a["supervisors"] = []
            a["intrus"] = 1
            b = data_routes.read_ref()
        self.assertEqual(len(b["supervisors"]), 2)
        self.assertNotIn("intrus", b)

    def test_manual_change_appears_after_the_ttl_only(self):
        self.assertEqual(len(self.data(self.c)["ref"]["interviewers"]), 2)
        self.db.interviewers.insert_one({"code_s": "S01", "code": "E3", "nom": "Enq3"})   # modification à la main dans MongoDB
        self.write()
        self.assertEqual(len(self.data(self.c)["ref"]["interviewers"]), 2)                # pas encore visible : dans le TTL
        with mock.patch("time.monotonic", return_value=time.monotonic() + data_routes.REF_TTL + 1):
            self.write()
            self.assertEqual(len(self.data(self.c)["ref"]["interviewers"]), 3)

    def test_export_uses_the_same_snapshot_and_is_admin_only(self):
        self.assertEqual(self.c.get("/api/export").status_code, 200)
        self.assertIsNotNone(self.cache.get("ref"))
        self.assertEqual(self.ali.get("/api/export").status_code, 403)
        self.assertEqual(self.obs.get("/api/export").status_code, 403)

    def test_per_user_account_data_is_not_cached(self):
        """Les comptes (`users`) ne passent jamais par ce cache : un mot de passe réinitialisé coupe la session aussitôt, cache chaud ou non."""
        self.data(self.c)
        self.data(self.ali)
        self.assertEqual(self.c.post("/api/users/S01/password", json={}).status_code, 200)
        self.assertEqual(self.ali.get("/api/data").status_code, 401)
        self.assertNotIn("users", str(self.cache.get("ref")))
        self.assertNotIn("hash", str(self.cache.get("ref")))
