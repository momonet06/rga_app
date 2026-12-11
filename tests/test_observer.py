"""Tests du compte « observateur » : créé par l'administrateur, lecture seule (tableau de bord sans statut des connexions + cartographie)."""
import unittest

from tests.test_app import JSON, Base


class ObservateurBase(Base):
    PW = "observe-2026"

    def setUp(self):
        super().setUp()
        self.login()                                                   # administrateur
        r = self.c.post("/api/observers", json={"nom": "Leila Trabelsi"})
        self.assertEqual(r.status_code, 200)
        self.code, self.tmp = r.get_json()["code"], r.get_json()["password"]
        self.obs = self.app.test_client()
        self.assertEqual(self.login(self.obs, self.code, self.tmp).status_code, 200)
        r = self.obs.post("/api/profile/password", json={"current": self.tmp, "new": self.PW})   # mot de passe temporaire à remplacer
        self.assertEqual(r.status_code, 200)


class CreationTests(Base):
    def setUp(self):
        super().setUp()
        self.login()

    def test_creation_par_l_administrateur(self):
        r = self.c.post("/api/observers", json={"nom": "  Leila   Trabelsi "})
        j = r.get_json()
        self.assertEqual((r.status_code, j["code"], j["nom"]), (200, "O01", "Leila Trabelsi"))
        self.assertGreaterEqual(len(j["password"]), 8)
        self.assertEqual(self.db.observers.find_one({"code": "O01"})["nom"], "Leila Trabelsi")
        self.assertTrue(self.db.users.find_one({"code": "O01"})["must_change"])           # mot de passe temporaire
        self.assertEqual(self.c.post("/api/observers", json={"nom": "Second"}).get_json()["code"], "O02")
        self.assertEqual([o["code"] for o in self.c.get("/api/observers").get_json()], ["O01", "O02"])

    def test_nom_obligatoire_unique_et_court(self):
        self.c.post("/api/observers", json={"nom": "Leila"})
        self.assertEqual(self.c.post("/api/observers", json={"nom": "leila"}).status_code, 400)     # doublon (casse ignorée)
        self.assertEqual(self.c.post("/api/observers", json={"nom": "   "}).status_code, 400)
        self.assertEqual(self.c.post("/api/observers", json={"nom": "x" * 61}).status_code, 400)
        self.assertEqual(self.db.observers.count_documents({}), 1)

    def test_le_code_n_entre_pas_en_collision_avec_un_superviseur(self):
        self.db.supervisors.insert_one({"code": "O01", "nom": "Hors norme"})
        self.assertEqual(self.c.post("/api/observers", json={"nom": "Leila"}).get_json()["code"], "O02")

    def test_reserve_a_l_administrateur(self):
        sup = self.app.test_client()
        self.assertEqual(self.login(sup, "S01", "passe-ali-123").status_code, 200)
        self.assertEqual(sup.get("/api/observers").status_code, 403)
        self.assertEqual(sup.post("/api/observers", json={"nom": "X"}).status_code, 403)
        self.assertEqual(sup.delete("/api/observers/O01", headers=JSON).status_code, 403)
        anon = self.app.test_client()
        self.assertEqual(anon.get("/api/observers").status_code, 401)
        self.assertEqual(self.db.observers.count_documents({}), 0)

    def test_supprimer_et_inconnu(self):
        self.c.post("/api/observers", json={"nom": "Leila"})
        self.assertEqual(self.c.delete("/api/observers/O01", headers=JSON).status_code, 200)
        self.assertEqual((self.db.observers.count_documents({}), self.db.users.count_documents({"code": "O01"})), (0, 0))
        self.assertEqual(self.c.delete("/api/observers/O01", headers=JSON).status_code, 404)

    def test_reinitialisation_du_mot_de_passe(self):
        self.c.post("/api/observers", json={"nom": "Leila"})
        r = self.c.post("/api/users/O01/password", json={})
        self.assertEqual((r.status_code, r.get_json()["must_change"]), (200, True))
        self.assertEqual(self.c.post("/api/users/O99/password", json={}).status_code, 404)


class ConnexionTests(ObservateurBase):
    def test_session_de_l_observateur(self):
        s = self.obs.get("/api/session").get_json()
        self.assertEqual((s["ok"], s["role"], s["name"], s["code"]), (True, "observateur", "Leila Trabelsi", self.code))
        self.assertNotIn("contact", s)

    def test_identifiant_insensible_a_la_casse(self):
        c = self.app.test_client()
        self.assertEqual(self.login(c, self.code.lower(), self.PW).status_code, 200)

    def test_mot_de_passe_temporaire_a_remplacer_avant_tout(self):
        r = self.c.post("/api/users/%s/password" % self.code, json={})          # nouveau mot de passe temporaire
        tmp = r.get_json()["password"]
        c = self.app.test_client()
        self.assertTrue(self.login(c, self.code, tmp).get_json()["must_change"])
        self.assertEqual(c.get("/api/data").status_code, 403)                   # refusé côté serveur tant qu'il n'est pas remplacé
        self.assertEqual(c.post("/api/profile/password", json={"current": tmp, "new": "autre-mdp-2026"}).status_code, 200)
        self.assertEqual(c.get("/api/data").status_code, 200)

    def test_mauvais_mot_de_passe(self):
        self.assertEqual(self.login(self.app.test_client(), self.code, "faux").status_code, 401)

    def test_changer_son_mot_de_passe(self):
        r = self.obs.post("/api/profile/password", json={"current": self.PW, "new": "nouveau-mdp-2026"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.obs.get("/api/data").status_code, 200)            # la session courante reste valide
        self.assertEqual(self.login(self.app.test_client(), self.code, self.PW).status_code, 401)
        self.assertEqual(self.login(self.app.test_client(), self.code, "nouveau-mdp-2026").status_code, 200)

    def test_desactivation_et_suppression_coupent_la_session(self):
        self.assertEqual(self.obs.get("/api/data").status_code, 200)
        self.c.delete(f"/api/users/{self.code}", headers=JSON)                  # désactiver
        self.assertEqual(self.obs.get("/api/data").status_code, 401)
        self.assertEqual(self.login(self.app.test_client(), self.code, self.PW).status_code, 401)
        r = self.c.post(f"/api/users/{self.code}/password", json={"password": "reactive-2026"})   # réactiver
        self.assertEqual(r.status_code, 200)
        c = self.app.test_client()
        self.login(c, self.code, "reactive-2026")
        self.c.delete(f"/api/observers/{self.code}", headers=JSON)              # supprimer
        self.assertEqual(c.get("/api/session").get_json()["ok"], True)           # (lecture de session seule)
        self.assertEqual(c.get("/api/data").status_code, 401)


class LectureSeuleTests(ObservateurBase):
    def test_tableau_de_bord_complet(self):
        admin, obs = self.c.get("/api/data").get_json(), self.obs.get("/api/data").get_json()
        for s in admin["ref"]["supervisors"]:                                    # seules différences : e-mail et téléphone des superviseurs
            s.pop("email", None), s.pop("gsm", None)
        self.assertEqual(obs, admin)                                             # pour le reste, mêmes données que l'administrateur
        self.assertEqual(len(obs["ref"]["supervisors"]), 2)                      # tous les superviseurs, pas un périmètre

    def test_cartographie_et_sondage(self):
        self.assertEqual(self.obs.get("/api/carto").status_code, 200)
        self.assertEqual(self.obs.post("/api/ping", json={}).status_code, 200)
        j = self.obs.get("/api/changes?presence=1").get_json()
        self.assertIn("rev", j)
        self.assertNotIn("presence", j)                                          # pas de statut des connexions

    def test_aucun_statut_des_connexions(self):
        self.assertEqual(self.obs.get("/api/presence").status_code, 403)
        presence = self.c.get("/api/presence").get_json()
        self.assertNotIn(self.code, {x["code"] for x in presence["superviseurs"]})   # l'observateur ne figure pas dans la liste des connexions

    def test_tout_le_reste_est_refuse(self):
        zid = "0" * 24
        avant = {n: self.db[n].count_documents({}) for n in ("suivi", "affectation", "notes", "drivers", "observers", "users")}
        interdits = [("get", "/api/notes"), ("get", "/api/notes/history"), ("get", "/api/notes/pdf?mois=2026-11"), ("get", "/api/users"),
                     ("get", "/api/observers"), ("get", "/api/export"), ("get", "/api/manual/admin"), ("get", "/api/manual/superviseur"),
                     ("post", "/api/suivi"), ("post", "/api/suivi/multi"), ("post", "/api/affectation"), ("post", "/api/affectation/multi"),
                     ("put", f"/api/suivi/{zid}"), ("put", f"/api/affectation/{zid}"), ("delete", f"/api/suivi/{zid}"), ("delete", f"/api/affectation/{zid}"),
                     ("put", "/api/notes"), ("delete", "/api/notes?mois=2026-11&role=enqueteur&cle=S01:E1"),
                     ("post", "/api/drivers"), ("put", "/api/drivers/C01"), ("delete", "/api/drivers/C01"),
                     ("post", "/api/observers"), ("delete", "/api/observers/O01"), ("post", "/api/users/S01/password"), ("delete", "/api/users/S01")]
        for method, url in interdits:
            r = getattr(self.obs, method)(url, json={"nom": "x", "role": "enqueteur"}) if method in ("post", "put") else getattr(self.obs, method)(url, headers=JSON)
            self.assertEqual(r.status_code, 403, f"{method.upper()} {url}")
        self.assertEqual(avant, {n: self.db[n].count_documents({}) for n in avant})   # rien n'a changé en base

    def test_manuel_de_l_observateur(self):
        r = self.obs.get("/api/manual/observateur")
        self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"))
        self.assertIn("manuel_observateur.pdf", r.headers["Content-Disposition"])

    def test_les_autres_roles_et_leurs_manuels(self):
        for role in ("admin", "superviseur", "observateur"):
            r = self.c.get(f"/api/manual/{role}")
            self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"), role)       # l'administrateur a les trois
        sup = self.app.test_client()
        self.login(sup, "S01", "passe-ali-123")
        self.assertEqual(sup.get("/api/manual/observateur").status_code, 403)
        self.assertEqual(sup.get("/api/manual/superviseur").status_code, 200)
        self.assertEqual(sup.get("/api/manual/admin").status_code, 403)


class PageTests(Base):
    def test_menus_par_role_dans_la_page(self):
        html = self.app.test_client().get("/").get_data(as_text=True)
        self.assertIn('data-v="suivi" data-roles="admin superviseur"', html)     # masqués à l'observateur
        self.assertIn('data-v="note" data-roles="admin superviseur"', html)
        self.assertIn('id="csup" data-roles="admin observateur"', html)          # « Enquêteurs par superviseur » visible de l'observateur
        self.assertIn('id="cpres"', html)
        self.assertIn('class="card adm" id="cpres"', html)                       # « Statut des connexions » : administrateur seulement
        self.assertIn('data-manual="observateur" data-roles="admin observateur"', html)


if __name__ == "__main__":
    unittest.main()
