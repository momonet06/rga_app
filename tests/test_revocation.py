"""Révocation des sessions : la déconnexion rend inutilisable un cookie copié avant, et changer APP_PASSWORD invalide les sessions admin."""
from unittest import mock

from rga import auth, clock, create_app
from tests.test_app import ENV, NOW_TEST, Base


class Revocation(Base):
    def cookie(self, client):
        c = client.get_cookie("rga")
        self.assertIsNotNone(c)
        return c.value

    def copie(self, valeur, app=None):
        pirate = (app or self.app).test_client()
        pirate.set_cookie("rga", valeur)
        return pirate

    def test_cookie_admin_copie_inutilisable_apres_deconnexion(self):
        c = self.app.test_client()
        self.login(c)
        valeur = self.cookie(c)
        self.assertEqual(self.copie(valeur).get("/api/export").status_code, 200)        # avant : le cookie copié fonctionne
        self.assertEqual(c.post("/api/logout", json={}).status_code, 200)
        pirate = self.copie(valeur)
        self.assertEqual(pirate.get("/api/export").status_code, 401)                    # avant le correctif : 200
        self.assertFalse(pirate.get("/api/session").get_json()["ok"])
        self.assertEqual(pirate.post("/api/logout", json={}).status_code, 200)          # idempotent, sans erreur

    def test_cookie_superviseur_copie_inutilisable_apres_deconnexion(self):
        c = self.app.test_client()
        self.login(c, "S01", "passe-ali-123")
        valeur = self.cookie(c)
        self.assertEqual(self.copie(valeur).get("/api/data").status_code, 200)
        c.post("/api/logout", json={})
        self.assertEqual(self.copie(valeur).get("/api/data").status_code, 401)

    def test_une_autre_session_du_meme_compte_n_est_pas_touchee(self):
        a, b = self.app.test_client(), self.app.test_client()
        self.login(a, "S01", "passe-ali-123")
        self.login(b, "S01", "passe-ali-123")
        a.post("/api/logout", json={})
        self.assertEqual(b.get("/api/data").status_code, 200)                           # l'autre navigateur reste connecté

    def test_changer_le_mot_de_passe_admin_invalide_les_sessions(self):
        c = self.app.test_client()
        self.login(c)
        valeur = self.cookie(c)
        meme = create_app(dict(ENV), dotenv=False)                                       # même configuration : le cookie reste valable
        self.assertTrue(self.copie(valeur, meme).get("/api/session").get_json()["ok"])
        autre = create_app(dict(ENV, APP_PASSWORD="nouveau-motdepasse-admin-34"), dotenv=False)
        self.assertFalse(self.copie(valeur, autre).get("/api/session").get_json()["ok"])
        self.assertEqual(self.copie(valeur, autre).get("/api/export").status_code, 401)

    def test_session_admin_sans_empreinte_refusee(self):
        c = self.app.test_client()
        self.login(c)
        with c.session_transaction() as s:
            s["pv"] = None                                                               # session antérieure à ce correctif
        self.assertEqual(c.get("/api/export").status_code, 401)

    def test_connexion_normale_inchangee(self):
        c = self.app.test_client()
        r = self.login(c)
        self.assertEqual(r.status_code, 200)
        with c.session_transaction() as s:
            self.assertEqual(len(s["sid"]), 16)
            self.assertTrue(s["pv"])
        self.assertEqual(c.get("/api/export").status_code, 200)
        self.assertEqual(c.post("/api/logout", json={}).status_code, 200)
        self.assertEqual(c.get("/api/export").status_code, 401)

    def test_liste_bornee_et_purgee(self):
        auth._REVOKED.clear()
        with self.app.app_context(), mock.patch.object(auth, "REVOKED_MAX", 3):
            for i in range(5):
                auth.revoke(f"s{i}")
            self.assertEqual(len(auth._REVOKED), 3)
            self.assertNotIn("s0", auth._REVOKED)                                        # la plus ancienne est sacrifiée
            self.assertIn("s4", auth._REVOKED)
            with mock.patch.object(clock, "now", lambda: NOW_TEST + 10_000):             # bien après idle_seconds + 60
                auth.revoke("tardive")
            self.assertEqual(set(auth._REVOKED), {"tardive"})                            # les entrées expirées sont purgées
            auth.revoke(None)
            auth.revoke("")
            self.assertEqual(len(auth._REVOKED), 1)
        auth._REVOKED.clear()
