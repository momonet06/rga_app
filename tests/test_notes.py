"""Tests de la notation mensuelle : barèmes, catégories, droits (administrateur / superviseur), chauffeurs, PDF et page.

Réutilise les outils de test_app.py (Base, seed, ENV) sans modifier ce fichier.
Lancer :  python -m unittest discover -s tests -t .
"""
import datetime as dt
import unittest

from rga import notes as N
from rga.exc import ValidationError
from tests.test_app import JSON, Base

NOW = dt.datetime(2026, 12, 6, 12, 0, tzinfo=dt.timezone.utc).timestamp()   # décembre 2026 (heure de Tunis)
MOIS = "2026-11"


class BaremeTests(unittest.TestCase):
    def test_categories_aux_bornes(self):
        attendu = {0: 0, 4: 0, 4.5: 0, 4.99: 0, 5: 1, 10: 1, 10.99: 1, 11: 2, 13: 2, 13.5: 2, 14: 3, 17: 3, 17.5: 3, 18: 4, 20: 4}
        for total, cat in attendu.items():
            self.assertEqual(N.categorie(total), cat, total)

    def test_total_superviseur_enqueteur(self):
        self.assertEqual(N.total_equipe(3, 8, 5, 4), 20)
        self.assertEqual(N.total_equipe(2.5, 6, 4, 2), 14.5)
        self.assertEqual(N.total_equipe(0, 0, 0, 5), 4)   # 5 samedis : seuls 4 points sont attribués

    def test_total_chauffeur(self):
        self.assertEqual(N.total_chauffeur(24), 120)
        self.assertEqual(N.total_chauffeur(12), 60)
        self.assertEqual(N.total_chauffeur(18), 90)
        self.assertEqual(N.total_chauffeur(0), 0)
        self.assertEqual(N.total_chauffeur(31), 120)      # plafonné à 120

    def test_chauffeur_sans_categorie(self):
        self.assertEqual(N.clean_note("chauffeur", {"jours": 20}), {"jours": 20, "total": 100})
        self.assertIn("categorie", N.clean_note("enqueteur", {"presence": 1, "rentabilite": 1, "qualite": 1, "samedis": 0}))

    def test_jours_limites_au_mois_note(self):
        self.assertEqual([N.days_in_month(m) for m in ("2026-11", "2026-12", "2026-02", "2028-02", "2100-02")], [30, 31, 28, 29, 28])
        self.assertEqual(N.clean_note("chauffeur", {"jours": 30}, "2026-11")["jours"], 30)
        self.assertEqual(N.clean_note("chauffeur", {"jours": 29}, "2028-02")["jours"], 29)        # année bissextile
        for jours, mois in ((31, "2026-11"), (29, "2026-02"), (30, "2028-02"), (32, "2026-12")):
            with self.assertRaises(ValidationError, msg=(jours, mois)):
                N.clean_note("chauffeur", {"jours": jours}, mois)

    def test_clean_note_calcule_total_et_categorie(self):
        v = N.clean_note("enqueteur", {"presence": "3", "rentabilite": "6,5", "qualite": 4, "samedis": 3, "total": 99, "categorie": 0})
        self.assertEqual((v["total"], v["categorie"]), (16.5, 3))   # le total envoyé par le client est ignoré
        v = N.clean_note("chauffeur", {"jours": 21})
        self.assertEqual((v["total"], "categorie" in v), (105, False))

    def test_valeurs_refusees(self):
        for role, d in (("superviseur", {"presence": 4, "rentabilite": 1, "qualite": 1, "samedis": 1}),
                        ("superviseur", {"presence": 1, "rentabilite": 9, "qualite": 1, "samedis": 1}),
                        ("superviseur", {"presence": 1, "rentabilite": 1, "qualite": 6, "samedis": 1}),
                        ("enqueteur", {"presence": 1, "rentabilite": 1, "qualite": 1, "samedis": 2.5}),
                        ("enqueteur", {"presence": 1, "rentabilite": 1, "qualite": 1, "samedis": 6}),
                        ("enqueteur", {"presence": -1, "rentabilite": 1, "qualite": 1, "samedis": 1}),
                        ("enqueteur", {"presence": "abc", "rentabilite": 1, "qualite": 1, "samedis": 1}),
                        ("enqueteur", {"presence": 1, "rentabilite": 1, "qualite": 1}),
                        ("chauffeur", {"jours": 32}), ("chauffeur", {"jours": 12.5}), ("chauffeur", {})):
            with self.assertRaises(ValidationError, msg=(role, d)):
                N.clean_note(role, d)

    def test_mois(self):
        self.assertEqual(N.clean_month("2026-11"), "2026-11")
        for bad in ("2026-13", "26-11", "", None, "2026-1"):
            with self.assertRaises(ValidationError):
                N.clean_month(bad)
        N.check_not_future("2026-12", "2026-12")
        with self.assertRaises(ValidationError):
            N.check_not_future("2027-01", "2026-12")


class NotesBase(Base):
    def setUp(self):
        super().setUp()
        self.t = NOW
        self.login()
        self.code = self.c.post("/api/drivers", json={"nom": "Karim", "code_s": "S01"}).get_json()["code"]   # chauffeur de Ali (S01)
        self.sup = self.app.test_client()
        self.assertEqual(self.login(self.sup, "S01", "passe-ali-123").status_code, 200)

    def put(self, client, role, cle, **vals):
        return client.put("/api/notes", json={"mois": MOIS, "role": role, "cle": cle, **vals})

    def liste(self, client):
        return client.get(f"/api/notes?mois={MOIS}").get_json()

    ENQ = {"presence": 3, "rentabilite": 8, "qualite": 5, "samedis": 4}


class DroitsTests(NotesBase):
    def test_non_connecte(self):
        c = self.app.test_client()
        self.assertEqual(c.get("/api/notes").status_code, 401)
        self.assertEqual(c.put("/api/notes", json={}).status_code, 401)
        self.assertEqual(c.get("/api/notes/pdf").status_code, 401)

    def test_admin_voit_tout_le_monde(self):
        j = self.liste(self.c)
        roles = [p["role"] for p in j["equipe"]]
        self.assertEqual((roles.count("superviseur"), roles.count("chauffeur"), roles.count("enqueteur")), (2, 1, 2))
        self.assertEqual(j["peut"], ["superviseur", "chauffeur", "enqueteur"])
        self.assertEqual((j["total"], j["total_chauffeur"], j["jours_ref"], j["bareme"]["rentabilite"]), (20, 120, 24, 8))

    def test_superviseur_voit_chauffeurs_et_ses_enqueteurs(self):
        j = self.liste(self.sup)
        self.assertEqual(j["peut"], ["chauffeur", "enqueteur"])
        self.assertEqual([(p["role"], p["nom"]) for p in j["equipe"]], [("chauffeur", "Karim"), ("enqueteur", "Enq1")])

    def test_superviseur_ne_note_pas_un_superviseur(self):
        self.assertEqual(self.put(self.sup, "superviseur", "S02", **self.ENQ).status_code, 403)
        self.assertEqual(self.put(self.c, "superviseur", "S02", **self.ENQ).status_code, 200)

    def test_superviseur_ne_note_que_ses_enqueteurs(self):
        self.assertEqual(self.put(self.sup, "enqueteur", "S01:E1", **self.ENQ).status_code, 200)
        self.assertEqual(self.put(self.sup, "enqueteur", "S02:E2", **self.ENQ).status_code, 404)   # enquêteur d'un autre superviseur
        self.assertEqual(self.put(self.sup, "chauffeur", self.code, jours=20).status_code, 200)
        self.assertEqual(self.put(self.c, "enqueteur", "S02:E2", **self.ENQ).status_code, 200)       # l'administrateur peut tout noter

    def test_superviseur_ne_supprime_pas_hors_perimetre(self):
        self.put(self.c, "enqueteur", "S02:E2", **self.ENQ)
        r = self.sup.delete(f"/api/notes?mois={MOIS}&role=enqueteur&cle=S02:E2", headers=JSON)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.db.notes.count_documents({}), 1)

    def test_role_inconnu(self):
        self.assertEqual(self.put(self.c, "admin", "x", **self.ENQ).status_code, 400)


class SaisieTests(NotesBase):
    def test_total_et_categorie_calcules_par_le_serveur(self):
        r = self.put(self.c, "enqueteur", "S01:E1", **self.ENQ, total=1, categorie=0)
        self.assertEqual(r.get_json()["note"]["total"], 20)
        self.assertEqual(r.get_json()["note"]["categorie"], 4)
        p = next(p for p in self.liste(self.c)["equipe"] if p["cle"] == "S01:E1")
        self.assertEqual((p["note"]["total"], p["note"]["categorie"], p["note"]["updatedBy"]["nom"]), (20, 4, "Administrateur"))

    def test_categories_enregistrees(self):
        for vals, cat in (({"presence": 0, "rentabilite": 2, "qualite": 1, "samedis": 1}, 0),     # 4
                          ({"presence": 1, "rentabilite": 3, "qualite": 1, "samedis": 0}, 1),     # 5
                          ({"presence": 3, "rentabilite": 4, "qualite": 3, "samedis": 1}, 2),     # 11
                          ({"presence": 3, "rentabilite": 6, "qualite": 4, "samedis": 1}, 3),     # 14
                          ({"presence": 3, "rentabilite": 7, "qualite": 5, "samedis": 3}, 4)):    # 18
            self.assertEqual(self.put(self.c, "superviseur", "S01", **vals).get_json()["note"]["categorie"], cat, vals)

    def test_chauffeur(self):
        n = self.put(self.c, "chauffeur", self.code, jours=18).get_json()["note"]
        self.assertEqual((n["jours"], n["total"], "categorie" in n), (18, 90, False))     # pas de catégorie pour les chauffeurs
        n = self.put(self.c, "chauffeur", self.code, jours=24).get_json()["note"]
        self.assertEqual((n["total"], "categorie" in n), (120, False))

    def test_jours_du_chauffeur_limites_au_mois_selectionne(self):
        self.assertEqual(self.put(self.c, "chauffeur", self.code, jours=31).status_code, 400)       # novembre : 30 jours
        self.assertEqual(self.put(self.c, "chauffeur", self.code, jours=30).status_code, 200)
        r = self.c.put("/api/notes", json={"mois": "2026-12", "role": "chauffeur", "cle": self.code, "jours": 31})   # décembre : 31 jours
        self.assertEqual(r.status_code, 200)
        self.assertEqual((self.liste(self.c)["jours_max"], self.c.get("/api/notes?mois=2026-12").get_json()["jours_max"]), (30, 31))

    def test_ancienne_note_de_chauffeur_perd_sa_categorie(self):
        self.db.notes.insert_one({"mois": MOIS, "role": "chauffeur", "cle": self.code, "jours": 18, "total": 90, "categorie": 3})
        p = next(p for p in self.liste(self.c)["equipe"] if p["role"] == "chauffeur")
        self.assertEqual((p["note"]["total"], "categorie" in p["note"]), (90, False))

    def test_une_seule_note_par_personne_et_par_mois(self):
        self.put(self.c, "enqueteur", "S01:E1", **self.ENQ)
        self.put(self.c, "enqueteur", "S01:E1", presence=1, rentabilite=1, qualite=1, samedis=0)
        self.assertEqual(self.db.notes.count_documents({}), 1)
        self.assertEqual(self.db.notes.find_one({})["total"], 3)
        # un autre mois = une autre note
        self.c.put("/api/notes", json={"mois": "2026-10", "role": "enqueteur", "cle": "S01:E1", **self.ENQ})
        self.assertEqual(self.db.notes.count_documents({}), 2)

    def test_mois_futur_refuse(self):
        r = self.c.put("/api/notes", json={"mois": "2027-01", "role": "enqueteur", "cle": "S01:E1", **self.ENQ})
        self.assertEqual(r.status_code, 400)
        r = self.c.put("/api/notes", json={"mois": "2026-12", "role": "enqueteur", "cle": "S01:E1", **self.ENQ})   # mois en cours : autorisé
        self.assertEqual(r.status_code, 200)

    def test_valeurs_invalides_refusees(self):
        self.assertEqual(self.put(self.c, "enqueteur", "S01:E1", **{**self.ENQ, "presence": 4}).status_code, 400)
        self.assertEqual(self.put(self.c, "chauffeur", self.code, jours=40).status_code, 400)
        self.assertEqual(self.db.notes.count_documents({}), 0)

    def test_suppression(self):
        self.put(self.c, "enqueteur", "S01:E1", **self.ENQ)
        self.assertEqual(self.c.delete(f"/api/notes?mois={MOIS}&role=enqueteur&cle=S01:E1", headers=JSON).status_code, 200)
        self.assertEqual(self.db.notes.count_documents({}), 0)

    def test_mois_par_defaut_et_invalide(self):
        self.assertEqual(self.c.get("/api/notes").get_json()["mois"], "2026-12")
        self.assertEqual(self.c.get("/api/notes?mois=2026-99").status_code, 400)


class ChauffeursTests(NotesBase):
    def test_reserve_a_l_administrateur(self):
        self.assertEqual(self.sup.post("/api/drivers", json={"nom": "Autre", "code_s": "S01"}).status_code, 403)
        self.assertEqual(self.sup.put(f"/api/drivers/{self.code}", json={"code_s": "S02"}).status_code, 403)
        self.assertEqual(self.sup.delete(f"/api/drivers/{self.code}", headers=JSON).status_code, 403)

    def test_codes_et_doublons(self):
        self.assertEqual(self.code, "C01")
        self.assertEqual(self.c.post("/api/drivers", json={"nom": "Sofien", "code_s": "S02"}).get_json()["code"], "C02")
        self.assertEqual(self.c.post("/api/drivers", json={"nom": "  Sofien ", "code_s": "S02"}).status_code, 400)
        self.assertEqual(self.c.post("/api/drivers", json={"nom": "   ", "code_s": "S02"}).status_code, 400)
        self.assertEqual(self.c.post("/api/drivers", json={"nom": "x" * 61, "code_s": "S02"}).status_code, 400)

    def test_suppression_efface_ses_notes(self):
        self.put(self.c, "chauffeur", self.code, jours=20)
        self.put(self.c, "enqueteur", "S01:E1", **self.ENQ)
        self.assertEqual(self.c.delete(f"/api/drivers/{self.code}", headers=JSON).status_code, 200)
        self.assertEqual([n["role"] for n in self.db.notes.find({})], ["enqueteur"])
        self.assertEqual(self.c.delete(f"/api/drivers/{self.code}", headers=JSON).status_code, 404)


class ChauffeursParSuperviseurTests(NotesBase):
    """Un chauffeur est rattaché à un superviseur (0, 1 ou plusieurs par superviseur) ; seul l'administrateur gère ce rattachement."""

    def setUp(self):
        super().setUp()
        self.sup2 = self.app.test_client()
        self.assertEqual(self.login(self.sup2, "S02", "passe-sami-123").status_code, 200)

    def chauffeurs(self, client):
        return [p["nom"] for p in self.liste(client)["equipe"] if p["role"] == "chauffeur"]

    def test_chaque_superviseur_ne_voit_que_ses_chauffeurs(self):
        self.assertEqual(self.chauffeurs(self.sup), ["Karim"])
        self.assertEqual(self.chauffeurs(self.sup2), [])                      # un superviseur peut n'avoir aucun chauffeur
        self.assertEqual(self.chauffeurs(self.c), ["Karim"])
        self.c.post("/api/drivers", json={"nom": "Sofien", "code_s": "S02"})
        self.c.post("/api/drivers", json={"nom": "Walid", "code_s": "S02"})   # …ou plusieurs
        self.assertEqual(self.chauffeurs(self.sup2), ["Sofien", "Walid"])
        self.assertEqual(self.chauffeurs(self.sup), ["Karim"])
        self.assertEqual(self.chauffeurs(self.c), ["Karim", "Sofien", "Walid"])
        eq = {p["nom"]: (p["groupe"], p["sup"]) for p in self.liste(self.c)["equipe"] if p["role"] == "chauffeur"}
        self.assertEqual(eq["Sofien"], ("Sami", "S02"))

    def test_un_superviseur_ne_note_pas_le_chauffeur_d_un_autre(self):
        self.assertEqual(self.put(self.sup2, "chauffeur", self.code, jours=20).status_code, 404)
        self.assertEqual(self.put(self.sup, "chauffeur", self.code, jours=20).status_code, 200)
        self.assertEqual(self.put(self.c, "chauffeur", self.code, jours=22).status_code, 200)   # l'administrateur peut tout noter
        self.assertEqual(self.sup2.delete(f"/api/notes?mois={MOIS}&role=chauffeur&cle={self.code}", headers=JSON).status_code, 404)
        self.assertEqual(self.db.notes.count_documents({}), 1)

    def test_historique_limite_au_superviseur_du_chauffeur(self):
        self.put(self.c, "chauffeur", self.code, jours=20)
        self.assertEqual(len(self.sup.get("/api/notes/history").get_json()["historique"]), 1)
        self.assertEqual(self.sup2.get("/api/notes/history").get_json()["historique"], [])
        self.assertEqual(self.sup2.get(f"/api/notes/history?role=chauffeur&cle={self.code}").status_code, 404)

    def test_seul_l_administrateur_ajoute_et_le_superviseur_est_obligatoire(self):
        self.assertEqual(self.sup.post("/api/drivers", json={"nom": "Autre", "code_s": "S01"}).status_code, 403)   # pas même pour lui-même
        self.assertEqual(self.c.post("/api/drivers", json={"nom": "Autre"}).status_code, 400)
        self.assertEqual(self.c.post("/api/drivers", json={"nom": "Autre", "code_s": ""}).status_code, 400)
        self.assertEqual(self.c.post("/api/drivers", json={"nom": "Autre", "code_s": "S99"}).status_code, 400)    # superviseur inconnu
        self.assertEqual(self.db.drivers.count_documents({}), 1)

    def test_changer_de_superviseur(self):
        self.put(self.c, "chauffeur", self.code, jours=20)
        self.assertEqual(self.c.put(f"/api/drivers/{self.code}", json={"code_s": "S02"}).status_code, 200)
        self.assertEqual((self.chauffeurs(self.sup), self.chauffeurs(self.sup2)), ([], ["Karim"]))
        self.assertEqual(self.put(self.sup2, "chauffeur", self.code, jours=24).status_code, 200)   # ses notes le suivent
        self.assertEqual(self.db.notes.count_documents({}), 1)
        self.assertEqual(self.c.put(f"/api/drivers/{self.code}", json={"code_s": "S99"}).status_code, 400)
        self.assertEqual(self.c.put(f"/api/drivers/{self.code}", json={"code_s": ""}).status_code, 400)
        self.assertEqual(self.c.put("/api/drivers/C99", json={"code_s": "S01"}).status_code, 404)

    def test_chauffeur_sans_superviseur_reste_visible_de_l_administrateur_seulement(self):
        self.db.drivers.insert_one({"code": "C09", "nom": "Ancien"})      # chauffeur créé avant le rattachement aux superviseurs
        eq = {p["nom"]: p for p in self.liste(self.c)["equipe"] if p["role"] == "chauffeur"}
        self.assertEqual((eq["Ancien"]["groupe"], eq["Ancien"]["sup"]), ("Sans superviseur", ""))
        self.assertNotIn("Ancien", self.chauffeurs(self.sup))
        self.assertNotIn("Ancien", self.chauffeurs(self.sup2))
        self.assertEqual(self.c.put("/api/drivers/C09", json={"code_s": "S02"}).status_code, 200)
        self.assertIn("Ancien", self.chauffeurs(self.sup2))


class TriTests(NotesBase):
    def test_tri_par_code_superviseur(self):
        self.db.interviewers.insert_one({"code_s": "S01", "code": "E10", "nom": "Zed"})
        self.db.interviewers.insert_one({"code_s": "S01", "code": "E2", "nom": "Amine"})
        self.c.post("/api/drivers", json={"nom": "Aaa", "code_s": "S02"})
        self.db.drivers.insert_one({"code": "C09", "nom": "Orphelin"})                       # sans superviseur : à la fin
        ordre = [(p["role"], p["code"]) for p in self.liste(self.c)["equipe"]]
        self.assertEqual(ordre, [("superviseur", "S01"), ("superviseur", "S02"),
                                 ("chauffeur", "C01"), ("chauffeur", "C02"), ("chauffeur", "C09"),          # S01, S02, puis sans superviseur
                                 ("enqueteur", "E1"), ("enqueteur", "E2"), ("enqueteur", "E10"), ("enqueteur", "E2")])   # S01 : E1, E2, E10 ; puis S02 : E2
        sups = [p["sup"] for p in self.liste(self.c)["equipe"] if p["role"] == "enqueteur"]
        self.assertEqual(sups, ["S01", "S01", "S01", "S02"])


class HistoriqueTests(NotesBase):
    """createdBy / updatedBy dans la collection notes + journal notes_history."""
    ADMIN = {"code": "admin", "nom": "Administrateur", "role": "admin"}
    ALI = {"code": "S01", "nom": "Ali", "role": "superviseur"}

    def hist(self, client=None, **q):
        qs = "&".join(f"{k}={v}" for k, v in {"mois": MOIS, **q}.items())
        return (client or self.c).get(f"/api/notes/history?{qs}")

    def test_created_by_et_updated_by(self):
        self.put(self.c, "enqueteur", "S01:E1", **self.ENQ)
        n = self.db.notes.find_one({})
        self.assertEqual((n["createdBy"], n["updatedBy"]), (self.ADMIN, self.ADMIN))
        self.assertEqual((n["createdAt"], n["updatedAt"]), (NOW, NOW))
        self.t = NOW + 100
        self.put(self.sup, "enqueteur", "S01:E1", presence=1, rentabilite=2, qualite=3, samedis=0)
        n = self.db.notes.find_one({})
        self.assertEqual(self.db.notes.count_documents({}), 1)
        self.assertEqual(n["createdBy"], self.ADMIN)          # le créateur ne change jamais
        self.assertEqual(n["createdAt"], NOW)
        self.assertEqual(n["updatedBy"], self.ALI)            # le dernier auteur est enregistré
        self.assertEqual(n["updatedAt"], NOW + 100)
        p = next(p for p in self.liste(self.sup)["equipe"] if p["cle"] == "S01:E1")["note"]
        self.assertEqual((p["createdBy"]["nom"], p["updatedBy"]["nom"]), ("Administrateur", "Ali"))

    def test_historique_creation_modification_suppression(self):
        self.put(self.c, "enqueteur", "S01:E1", **self.ENQ)
        self.t += 60
        self.put(self.sup, "enqueteur", "S01:E1", presence=2, rentabilite=8, qualite=5, samedis=4)
        self.t += 60
        self.c.delete(f"/api/notes?mois={MOIS}&role=enqueteur&cle=S01:E1", headers=JSON)
        h = self.hist(role="enqueteur", cle="S01:E1").get_json()["historique"]
        self.assertEqual([e["action"] for e in h], ["delete", "update", "create"])    # du plus récent au plus ancien
        suppr, modif, creation = h
        self.assertIsNone(creation["before"])
        self.assertEqual((creation["after"]["total"], creation["after"]["categorie"]), (20, 4))
        self.assertEqual((modif["before"]["presence"], modif["after"]["presence"], modif["after"]["total"]), (3, 2, 19))
        self.assertEqual(modif["changedBy"], self.ALI)
        self.assertEqual((suppr["before"]["total"], suppr["after"]), (19, None))
        self.assertEqual((creation["changedBy"], creation["changedAt"], creation["nom"]), (self.ADMIN, NOW, "Enq1"))
        self.assertEqual(self.db.notes.count_documents({}), 0)                       # la note a disparu, pas son historique
        self.assertEqual(self.db.notes_history.count_documents({}), 3)

    def test_enregistrement_identique_ne_change_rien(self):
        self.put(self.c, "enqueteur", "S01:E1", **self.ENQ)
        self.t += 60
        r = self.put(self.sup, "enqueteur", "S01:E1", **self.ENQ)
        self.assertEqual((r.status_code, r.get_json()["changed"]), (200, False))
        self.assertEqual(self.db.notes_history.count_documents({}), 1)
        n = self.db.notes.find_one({})
        self.assertEqual((n["updatedBy"], n["updatedAt"]), (self.ADMIN, NOW))        # ni nouvel auteur, ni nouvelle date

    def test_historique_filtre_par_mois(self):
        self.put(self.c, "enqueteur", "S01:E1", **self.ENQ)
        self.c.put("/api/notes", json={"mois": "2026-10", "role": "enqueteur", "cle": "S01:E1", **self.ENQ})
        self.assertEqual(len(self.hist(self.c).get_json()["historique"]), 1)
        self.assertEqual(len(self.c.get("/api/notes/history").get_json()["historique"]), 2)
        self.assertEqual(self.hist(mois="2026-13").status_code, 400)

    def test_superviseur_ne_voit_que_son_perimetre(self):
        self.put(self.c, "superviseur", "S02", **self.ENQ)          # hors périmètre d'un superviseur
        self.put(self.c, "enqueteur", "S02:E2", **self.ENQ)         # enquêteur d'un autre superviseur
        self.put(self.c, "enqueteur", "S01:E1", **self.ENQ)
        self.put(self.c, "chauffeur", self.code, jours=20)
        vus = {(e["role"], e["cle"]) for e in self.hist(self.sup).get_json()["historique"]}
        self.assertEqual(vus, {("enqueteur", "S01:E1"), ("chauffeur", self.code)})
        self.assertEqual(len(self.hist(self.c).get_json()["historique"]), 4)          # l'administrateur voit tout
        self.assertEqual(self.hist(self.sup, role="superviseur", cle="S02").status_code, 403)
        self.assertEqual(self.hist(self.sup, role="enqueteur", cle="S02:E2").status_code, 404)

    def test_historique_non_connecte(self):
        self.assertEqual(self.app.test_client().get("/api/notes/history").status_code, 401)

    def test_suppression_d_un_chauffeur_garde_l_historique(self):
        self.put(self.c, "chauffeur", self.code, jours=20)
        self.t += 60
        self.put(self.c, "chauffeur", self.code, jours=22)
        self.t += 60
        self.c.delete(f"/api/drivers/{self.code}", headers=JSON)
        self.assertEqual(self.db.notes.count_documents({}), 0)
        h = self.c.get("/api/notes/history").get_json()["historique"]
        self.assertEqual([e["action"] for e in h], ["delete", "update", "create"])
        self.assertEqual((h[0]["reason"], h[0]["changedBy"], h[0]["before"]["total"]), ("Chauffeur supprimé", self.ADMIN, 110))

    def test_note_ancienne_sans_createdby(self):   # notes enregistrées avant l'ajout des champs d'audit
        self.db.notes.insert_one({"mois": MOIS, "role": "enqueteur", "cle": "S01:E1", "presence": 1, "rentabilite": 1, "qualite": 1,
                                  "samedis": 0, "total": 3, "categorie": 0, "par": "Ancien", "maj": 5.0})
        p = next(p for p in self.liste(self.c)["equipe"] if p["cle"] == "S01:E1")["note"]
        self.assertEqual((p["updatedBy"], p["updatedAt"]), ({"nom": "Ancien"}, 5.0))
        self.assertNotIn("createdBy", p)


class PdfEtPageTests(NotesBase):
    def test_pdf(self):
        self.put(self.c, "enqueteur", "S01:E1", **self.ENQ)
        self.put(self.c, "chauffeur", self.code, jours=18)
        for client in (self.c, self.sup):
            r = client.get(f"/api/notes/pdf?mois={MOIS}")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.mimetype, "application/pdf")
            self.assertTrue(r.data.startswith(b"%PDF"))
            self.assertIn(f"notes_{MOIS}.pdf", r.headers["Content-Disposition"])

    def test_pdf_mois_invalide(self):
        self.assertEqual(self.c.get("/api/notes/pdf?mois=abc").status_code, 400)

    def test_menu_note_dans_la_page(self):
        html = self.app.test_client().get("/").get_data(as_text=True)
        self.assertIn('data-v="note"', html)
        self.assertIn('id="v-note"', html)
        self.assertLess(html.index("/static/js/account.js"), html.index("/static/js/notes.js"))
        self.assertLess(html.index("/static/js/notes.js"), html.index("/static/js/main.js"))


if __name__ == "__main__":
    unittest.main()
