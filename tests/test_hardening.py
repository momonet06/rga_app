"""Non-régression des correctifs d'audit : dates de saisie, cohérence délégation/ZDA, affectations, périmètre des données,
index MongoDB, journalisation des connexions, isolation des tests."""
import datetime as dt
import os
import unittest
from unittest import mock

from pymongo.errors import PyMongoError

from rga import report
from rga.config import Settings
from rga.routes import data_routes
from tests.test_app import ENV, Base, generate_password_hash

ALI = ("S01", "passe-ali-123")


class Contexte(Base):
    """Base + une 2e délégation (Hammamet) ; Ali a la ZDA 101 (délégation Nabeul)."""

    def setUp(self):
        super().setUp()
        self.db.delegations.insert_one({"code": "D2", "nom": "Hammamet"})
        self.adm = self.app.test_client()
        self.login(self.adm)
        self.ali = self.app.test_client()
        self.login(self.ali, *ALI)

    def suivi(self, **kw):
        row = {"date_jour": "2026-11-05", "Delegation": "Nabeul", "ZDA": 101, "Interviewer": "Enq1", "nbre_Entretien": 4}
        return {**row, **kw}


class DateDeSaisie(Contexte):
    def test_date_future_refusee(self):          # 2062 au lieu de 2026 : décalait toute la fenêtre du rapport PDF
        r = self.ali.post("/api/suivi", json=self.suivi(date_jour="2062-11-06"))
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "La date ne peut pas être dans le futur"))
        self.assertEqual(self.db.suivi.count_documents({}), 0)

    def test_demain_refuse_aujourdhui_et_hier_acceptes(self):   # NOW_TEST = 15/11/2026 12:00 UTC = 13:00 à Tunis
        self.assertEqual(self.ali.post("/api/suivi", json=self.suivi(date_jour="2026-11-16")).status_code, 400)
        self.assertEqual(self.ali.post("/api/suivi", json=self.suivi(date_jour="2026-11-15")).status_code, 200)
        self.assertEqual(self.ali.post("/api/suivi", json=self.suivi(date_jour="2026-11-14")).status_code, 200)

    def test_date_avant_le_debut_de_campagne_refusee(self):
        r = self.ali.post("/api/suivi", json=self.suivi(date_jour="2025-12-31"))
        self.assertEqual(r.status_code, 400)
        self.assertIn("début de la campagne", r.get_json()["error"])

    def test_debut_de_campagne_configurable(self):
        self.assertEqual(Settings(dict(ENV, SUIVI_MIN_DATE="2026-10-01"), False).suivi_min_date, dt.date(2026, 10, 1))
        self.assertEqual(Settings(dict(ENV, SUIVI_MIN_DATE="n'importe quoi"), False).suivi_min_date, dt.date(2026, 1, 1))

    def test_saisie_groupee_et_modification_aussi(self):
        r = self.ali.post("/api/suivi/multi", json={"date_jour": "2062-11-06", "Delegation": "Nabeul", "ZDA": 101,
                                                    "lignes": [{"Interviewer": "Enq1", "nbre_Entretien": 3}]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Ligne 1", r.get_json()["error"])
        rid = self.ali.post("/api/suivi", json=self.suivi()).get_json()["id"]
        self.assertEqual(self.ali.put(f"/api/suivi/{rid}", json=self.suivi(date_jour="2062-11-06")).status_code, 400)

    def test_le_rapport_garde_sa_fenetre(self):
        self.ali.post("/api/suivi", json=self.suivi())
        self.ali.post("/api/suivi", json=self.suivi(date_jour="2062-11-06"))   # refusée : la fenêtre reste en 2026
        rows = [(d["date_jour"].date(), d["Delegation"], d["nbre_Entretien"]) for d in self.db.suivi.find({})]
        a = report.analyse(rows, ["Nabeul"], {"Nabeul": 80}, today=dt.date(2026, 11, 15))
        self.assertEqual(a["days"][-1], dt.date(2026, 11, 15))


class DelegationDeLaZda(Contexte):
    def test_suivi_sous_une_autre_delegation_refuse(self):   # créditait les entretiens de Nabeul à Hammamet
        r = self.ali.post("/api/suivi", json=self.suivi(Delegation="Hammamet"))
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "La ZDA 101 appartient à la délégation « Nabeul »"))
        self.assertEqual(self.db.suivi.count_documents({}), 0)

    def test_modification_vers_une_autre_delegation_refusee(self):
        rid = self.ali.post("/api/suivi", json=self.suivi()).get_json()["id"]
        self.assertEqual(self.ali.put(f"/api/suivi/{rid}", json=self.suivi(Delegation="Hammamet")).status_code, 400)

    def test_saisie_groupee(self):
        r = self.ali.post("/api/suivi/multi", json={"date_jour": "2026-11-05", "Delegation": "Hammamet", "ZDA": 101,
                                                    "lignes": [{"Interviewer": "Enq1", "nbre_Entretien": 3}]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("appartient à la délégation « Nabeul »", r.get_json()["error"])

    def test_cas_normal_inchange(self):
        self.assertEqual(self.ali.post("/api/suivi", json=self.suivi()).status_code, 200)

    def test_referentiel_incomplet_ne_bloque_pas(self):   # ZDA affectée mais absente de `zda` : comportement d'avant conservé
        self.db.zda.docs[:] = [z for z in self.db.zda.docs if z["code"] != 101]
        self.assertEqual(self.ali.post("/api/suivi", json=self.suivi()).status_code, 200)


class AffectationControlee(Contexte):
    def aff(self, **kw):
        row = {"Jour": "2026-11-05", "Delegation": "Nabeul", "Secteur": "S1", "ZDA": 101, "Supervisor": "Ali"}
        return {**row, **kw}

    def test_zda_inconnue(self):
        r = self.adm.post("/api/affectation", json=self.aff(ZDA=999999))
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "ZDA 999999 inconnue"))

    def test_superviseur_inconnu(self):   # une faute de frappe créait une affectation orpheline que personne ne voyait
        r = self.adm.post("/api/affectation", json=self.aff(Supervisor="Fantome"))
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "Superviseur inconnu"))

    def test_delegation_incoherente(self):
        r = self.adm.post("/api/affectation", json=self.aff(Delegation="Hammamet"))
        self.assertEqual(r.status_code, 400)
        self.assertIn("appartient à la délégation « Nabeul »", r.get_json()["error"])

    def test_modification_controlee_aussi(self):
        rid = self.adm.post("/api/affectation", json=self.aff()).get_json()["id"]
        self.assertEqual(self.adm.put(f"/api/affectation/{rid}", json=self.aff(Supervisor="Fantome")).status_code, 400)
        self.assertEqual(self.adm.put(f"/api/affectation/{rid}", json=self.aff(Supervisor="Sami")).status_code, 200)

    def test_cas_normal_et_multiple(self):
        self.assertEqual(self.adm.post("/api/affectation", json=self.aff()).status_code, 200)
        r = self.adm.post("/api/affectation/multi", json={"Jour": "2026-11-05", "Delegation": "Nabeul", "Secteur": "S1",
                                                          "Supervisor": "Ali", "zda": [101, 102]})
        self.assertEqual((r.status_code, r.get_json()["n"]), (200, 2))
        r = self.adm.post("/api/affectation/multi", json={"Jour": "2026-11-05", "Delegation": "Nabeul", "Secteur": "S1",
                                                          "Supervisor": "Fantome", "zda": [101]})
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "Superviseur inconnu"))


class PerimetreDesDonnees(Contexte):
    def test_superviseur_ne_lit_que_ses_lignes(self):
        self.adm.post("/api/suivi", json=self.suivi(ZDA=102, Interviewer="Enq2"))   # ZDA de Sami
        self.ali.post("/api/suivi", json=self.suivi())
        with mock.patch.object(data_routes, "read_rows", wraps=data_routes.read_rows) as rr:
            d = self.ali.get("/api/data").get_json()
        filtres = {c.args[0]: c.args[1] for c in rr.call_args_list}
        self.assertEqual(filtres["affectation"], {"Supervisor": "Ali"})            # filtré dans MongoDB, pas en Python
        self.assertEqual(filtres["suivi"], {"ZDA": {"$in": [101]}})
        self.assertEqual([x["ZDA"] for x in d["suivi"]], [101])
        self.assertEqual([x["ZDA"] for x in d["affectation"]], [101])

    def test_meme_resultat_que_le_filtrage_complet(self):
        for z, who in ((101, "Enq1"), (102, "Enq2")):
            self.adm.post("/api/suivi", json=self.suivi(ZDA=z, Interviewer=who))
        tout = self.adm.get("/api/data").get_json()
        d = self.ali.get("/api/data").get_json()
        self.assertEqual(d["suivi"], [x for x in tout["suivi"] if x["ZDA"] == 101])
        self.assertEqual(d["affectation"], [x for x in tout["affectation"] if x["Supervisor"] == "Ali"])

    def test_observateur_sans_coordonnees_des_superviseurs(self):
        for s in self.db.supervisors.docs:
            s["email"], s["gsm"] = "x@exemple.tn", "+216 99 999 999"
        o = self.adm.post("/api/observers", json={"nom": "Visiteur"}).get_json()
        obs = self.app.test_client()
        self.login(obs, o["code"], o["password"])
        obs.post("/api/profile/password", json={"current": o["password"], "new": "nouveau-mdp-123"})
        # l'admin charge d'abord (remplit le cache) : l'observateur ne doit jamais recevoir la réponse de l'admin
        admin_sups = self.adm.get("/api/data").get_json()["ref"]["supervisors"]
        obs_sups = obs.get("/api/data").get_json()["ref"]["supervisors"]
        self.assertTrue(all(s["gsm"] and s["email"] for s in admin_sups))
        self.assertEqual({tuple(sorted(s)) for s in obs_sups}, {("code", "nom")})
        self.assertEqual(len(obs_sups), 2)
        # et dans l'autre sens : l'admin garde ses coordonnées même si l'observateur a chargé le premier
        self.assertTrue(all("gsm" in s for s in self.adm.get("/api/data").get_json()["ref"]["supervisors"]))

    def test_superviseur_garde_sa_fiche(self):
        self.db.supervisors.docs[0]["gsm"] = "+216 98 000 000"
        s = self.ali.get("/api/data").get_json()["ref"]["supervisors"][0]
        self.assertEqual(s["gsm"], "+216 98 000 000")


class IndexMongo(Base):
    def test_nouvelle_tentative_apres_un_echec(self):
        from rga import db as rdb
        with mock.patch.object(rdb, "ensure_indexes", side_effect=PyMongoError("injoignable")) as ei:
            from rga import create_app
            app = create_app(dict(ENV), dotenv=False)
            st = app.extensions["rga.indexes"]
            self.assertFalse(st["ok"])
            self.assertEqual(ei.call_count, 1)
            app.test_client().get("/api/session")                   # trop tôt : pas de nouvelle tentative
            self.assertEqual(ei.call_count, 1)
            st["next"] = 0.0                                        # le délai est écoulé
            ei.side_effect = None                                   # MongoDB est revenu
            app.test_client().get("/healthz")                       # jamais sur /healthz
            self.assertEqual(ei.call_count, 1)
            app.test_client().get("/api/session")
            self.assertEqual(ei.call_count, 2)
            self.assertTrue(st["ok"])
            app.test_client().get("/api/session")                   # réussi : plus jamais
            self.assertEqual(ei.call_count, 2)


class IndexUniciteSuivi(Base):
    """ensure_indexes : seule l'impossibilité « doublons existants » est tolérée, jamais une coupure réseau."""

    def _essai(self, erreur):
        from pymongo.errors import PyMongoError  # noqa: F401
        from rga import db as rdb

        class Coll:
            def create_index(self, *a, **k): pass

        class Suivi(Coll):
            def create_index(self, keys, **k):
                if k.get("name") == "uniq_suivi_date_zda_enqueteur":
                    raise erreur

        class Base_:
            def __getattr__(self, n): return Suivi() if n == "suivi" else Coll()

        rdb.ensure_indexes(Base_())

    def test_coupure_reseau_remonte_pour_etre_reessayee(self):
        from pymongo.errors import ConnectionFailure
        with self.assertRaises(ConnectionFailure):
            self._essai(ConnectionFailure("coupure"))

    def test_doublons_existants_tolere_et_journalise(self):
        from pymongo.errors import OperationFailure
        with self.assertLogs("rga.db", "WARNING") as cm:
            self._essai(OperationFailure("E11000 duplicate key"))
        self.assertIn("doublons existants", cm.output[0])


class JournalDesConnexions(Base):
    def test_echec_journalise_sans_mot_de_passe(self):
        with self.assertLogs(self.app.logger, "WARNING") as cm:
            self.app.test_client().post("/api/login", json={"login": "S01", "password": "SECRET-PERDU"})
        self.assertRegex(cm.output[0], r"login_echec ip=127\.0\.0\.1 compte=s01")
        self.assertNotIn("SECRET-PERDU", "\n".join(cm.output))

    def test_mot_de_passe_tape_dans_le_champ_identifiant(self):
        with self.assertLogs(self.app.logger, "WARNING") as cm:
            self.app.test_client().post("/api/login", json={"login": "MonMotDePasse-12345", "password": "x"})
        self.assertIn("compte=?", cm.output[0])
        self.assertNotIn("MonMotDePasse", cm.output[0])

    def test_succes_et_blocage(self):
        with self.assertLogs(self.app.logger, "INFO") as cm:
            self.login()
            for _ in range(5):
                self.app.test_client().post("/api/login", json={"login": "admin", "password": "faux"})
            self.app.test_client().post("/api/login", json={"login": "admin", "password": "faux"})
        sortie = "\n".join(cm.output)
        self.assertIn("login_ok ip=127.0.0.1 compte=admin role=admin", sortie)
        self.assertIn("login_bloque", sortie)


class IsolationDesTests(unittest.TestCase):
    def test_pas_de_connexion_mongodb_reelle(self):
        """La suite ne doit jamais parler à un vrai MongoDB (sauf RGA_TEST_REAL_MONGO=1)."""
        if os.environ.get("RGA_TEST_REAL_MONGO") == "1":
            self.skipTest("MongoDB réel demandé explicitement")
        import pymongo
        self.assertEqual(pymongo.MongoClient.__module__, "tests.fakes")

    def test_hachage_leger_dans_les_tests(self):
        self.assertTrue(generate_password_hash("x").startswith("pbkdf2:sha256:1000$"))


if __name__ == "__main__":
    unittest.main()


class ControleIntegrite(Contexte):
    """`rga.integrity.check` : lecture seule, mêmes règles que les saisies."""

    def test_donnees_saines(self):
        from rga import integrity
        self.ali.post("/api/suivi", json=self.suivi())
        self.assertEqual(integrity.check(self.db, dt.date(2026, 1, 1), dt.date(2026, 11, 15)), {})

    def test_anomalies_detectees_sans_rien_modifier(self):
        from rga import integrity
        d = dt.datetime
        self.db.suivi.insert_one({"date_jour": d(2062, 11, 6), "Delegation": "Hammamet", "ZDA": 101, "Interviewer": "Enq1", "nbre_Entretien": 1})
        self.db.affectation.insert_one({"Jour": d(2026, 11, 1), "Delegation": "Nabeul", "Secteur": "S1", "ZDA": 999, "Supervisor": "Fantome"})
        avant = (len(self.db.suivi.docs), len(self.db.affectation.docs))
        res = integrity.check(self.db, dt.date(2026, 1, 1), dt.date(2026, 11, 15))
        self.assertEqual({k: v["n"] for k, v in res.items()},
                         {"suivi_date_hors_campagne": 1, "suivi_delegation_incoherente": 1,
                          "affectation_zda_inconnue": 1, "affectation_superviseur_inconnu": 1})
        self.assertEqual(res["suivi_delegation_incoherente"]["exemples"][0]["attendue"], "Nabeul")
        self.assertEqual((len(self.db.suivi.docs), len(self.db.affectation.docs)), avant)   # lecture seule


class ExportExcel(Contexte):
    """/api/export : exact (formats, anti-injection de formules) et rapide à volume réaliste."""

    def classeur(self):
        import io
        from openpyxl import load_workbook
        r = self.adm.get("/api/export")
        self.assertEqual(r.status_code, 200)
        return load_workbook(io.BytesIO(r.data))

    def test_formule_reste_du_texte_et_date_formatee(self):
        self.db.supervisors.insert_one({"code": "S09", "nom": "=1+1"})     # un nom saisi par un administrateur ne doit jamais être évalué par Excel
        self.ali.post("/api/suivi", json=self.suivi())
        wb = self.classeur()
        sups = wb["ref_supervisors"]
        cellules = [c for row in sups.iter_rows(min_row=2) for c in row if c.value == "=1+1"]
        self.assertTrue(cellules, "la valeur doit être exportée")
        self.assertTrue(all(c.data_type == "s" for c in cellules), "doit rester du texte, pas une formule")
        self.assertEqual(wb["suivi"]["A2"].number_format, "dd/mm/yyyy")
        self.assertEqual(wb["suivi"].max_row, 2)

    def test_export_rapide_avec_20000_lignes(self):
        """Avant : coût quadratique (ws.max_row recalculé à chaque ligne), ~85 s pour 20 000 lignes, au-delà du délai gunicorn de 60 s."""
        import time
        base = dt.datetime(2026, 9, 1)
        self.db.suivi.insert_many([{"date_jour": base + dt.timedelta(days=i % 60), "Delegation": "Nabeul", "ZDA": 101,
                                    "Interviewer": "Enq1", "nbre_Entretien": i % 9} for i in range(20000)])
        t = time.perf_counter()
        wb = self.classeur()
        duree = time.perf_counter() - t
        self.assertEqual(wb["suivi"].max_row, 20001)
        self.assertLess(duree, 20, f"export trop lent : {duree:.1f} s")


class AffectationEnLot(Contexte):
    """200 ZDA en une requête : nombre d'allers-retours MongoDB borné (chacun coûte plusieurs ms avec un MongoDB distant)."""

    LOT = {"Jour": "2026-11-05", "Delegation": "Nabeul", "Secteur": "S1", "Supervisor": "Ali"}

    def setUp(self):
        super().setUp()
        for i in range(200):
            self.db.zda.insert_one({"code": 5000 + i, "sect": "S1", "expl": 10})

    def lecture_ops(self, fonction):
        from tests import fakes
        compte = {"n": 0}
        originaux = {}
        for nom in ("find", "find_one", "count_documents", "distinct"):
            originaux[nom] = getattr(fakes.Collection, nom)

            def espion(self, *a, _f=originaux[nom], **k):
                compte["n"] += 1
                return _f(self, *a, **k)
            setattr(fakes.Collection, nom, espion)
        try:
            r = fonction()
        finally:
            for nom, f in originaux.items():
                setattr(fakes.Collection, nom, f)
        return r, compte["n"]

    def test_nombre_de_lectures_borne(self):
        """Avant : ~1 000 lectures pour 200 ZDA (3 par ZDA pour la délégation + 2 par ZDA pour l'existence)."""
        r, n = self.lecture_ops(lambda: self.adm.post("/api/affectation/multi", json={**self.LOT, "zda": list(range(5000, 5200))}))
        self.assertEqual((r.status_code, r.get_json()["n"]), (200, 200))
        self.assertLessEqual(n, 15, f"{n} lectures MongoDB")
        self.assertEqual(self.db.affectation.count_documents({"ZDA": {"$gte": 5000}}), 200)

    def test_zda_inconnue_au_milieu_du_lot(self):
        zs = list(range(5000, 5100)) + [999999] + list(range(5100, 5110))
        r = self.adm.post("/api/affectation/multi", json={**self.LOT, "zda": zs})
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "ZDA 999999 inconnue"))
        self.assertEqual(self.db.affectation.count_documents({"ZDA": {"$gte": 5000}}), 0)       # tout ou rien

    def test_delegation_incoherente_dans_le_lot(self):
        r = self.adm.post("/api/affectation/multi", json={**self.LOT, "Delegation": "Hammamet", "zda": [5000, 5001]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("appartient à la délégation « Nabeul »", r.get_json()["error"])

    def test_valeur_invalide_et_doublon_gardent_leur_message(self):
        r = self.adm.post("/api/affectation/multi", json={**self.LOT, "zda": [5000, "abc"]})
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "ZDA abc : Champs invalides ou manquants"))
        r = self.adm.post("/api/affectation/multi", json={**self.LOT, "zda": [5000, 5001, 5000]})
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "ZDA 5000 en double"))
        r = self.adm.post("/api/affectation/multi", json={**self.LOT, "Delegation": "Inconnue", "zda": [5000]})
        self.assertEqual((r.status_code, r.get_json()["error"]), (400, "ZDA 5000 : Délégation inconnue"))


class IndexDeclares(unittest.TestCase):
    """Index créés par ensure_indexes : chaque clé de recherche fréquente doit en avoir un (audit des requêtes réelles de la suite de tests)."""

    @staticmethod
    def declares():
        import collections
        from rga import db as rdb
        idx = collections.defaultdict(list)

        class Coll:
            def __init__(self, nom): self.nom = nom

            def create_index(self, keys, **k):
                ks = [keys] if isinstance(keys, str) else [x[0] if isinstance(x, tuple) else x for x in keys]
                idx[self.nom].append((tuple(ks), k))

        class Base_:
            def __getattr__(self, nom): return Coll(nom)

        rdb.ensure_indexes(Base_())
        return idx

    def test_referentiel_indexe_par_code_et_sans_unicite(self):
        idx = self.declares()
        for coll in ("zda", "sectors"):
            self.assertIn((("code",), {}), idx[coll], f"{coll}.code doit être indexé, sans contrainte d'unicité (doublons historiques possibles)")

    def test_filtres_du_journal_indexes(self):
        noms = {k.get("name") for _, k in self.declares()["audit"]}
        self.assertTrue({"idx_audit_ref", "idx_audit_actor", "idx_audit_action", "idx_audit_sheet"} <= noms)

    def test_aucun_index_unique_nouveau_sur_des_donnees_existantes(self):
        """Seuls ces index uniques sont autorisés : un index unique échoue s'il existe déjà des doublons et bloquerait la suite."""
        uniques = {(c, ks) for c, lst in self.declares().items() for ks, k in lst if k.get("unique")}
        autorises = {("users", ("code",)), ("supervisors", ("code",)), ("observers", ("code",)), ("drivers", ("code",)),
                     ("notes", ("mois", "role", "cle")), ("suivi", ("date_jour", "ZDA", "Interviewer"))}
        self.assertEqual(uniques - autorises, set())
