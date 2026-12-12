"""Piste d'audit des saisies : qui a créé / modifié / supprimé quoi, et quand."""
import io
import json
import unittest
from unittest import mock

from pymongo.errors import PyMongoError

from tests.test_app import JSON, Base

ALI = ("S01", "passe-ali-123")
SAMI = ("S02", "passe-sami-123")


class Audit(Base):
    def setUp(self):
        super().setUp()
        self.db.interviewers.insert_one({"code_s": "S01", "code": "E3", "nom": "Enq3"})   # 2e enquêteur d'Ali
        self.adm = self.app.test_client()
        self.login(self.adm)
        self.ali = self.app.test_client()
        self.login(self.ali, *ALI)

    def ligne(self, **kw):
        return {**{"date_jour": "2026-11-05", "Delegation": "Nabeul", "ZDA": 101, "Interviewer": "Enq1", "nbre_Entretien": 4}, **kw}

    def journal(self):
        return list(self.db.audit.docs)

    def creer(self, c=None, **kw):
        r = (c or self.ali).post("/api/suivi", json=self.ligne(**kw))
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()["id"]


class Creation(Audit):
    def test_creation_par_un_superviseur(self):
        rid = self.creer()
        (e,) = self.journal()
        self.assertEqual((e["actor"], e["actor_name"], e["role"], e["action"], e["sheet"], e["ref"]),
                         ("S01", "Ali", "superviseur", "create", "suivi", rid))
        self.assertEqual(e["after"], {"date_jour": "2026-11-05", "Delegation": "Nabeul", "ZDA": 101, "Interviewer": "Enq1", "nbre_Entretien": 4})
        self.assertEqual(e["at"].isoformat(), "2026-11-15T12:00:00")   # horloge simulée, en UTC
        self.assertNotIn("before", e)

    def test_les_lignes_portent_leur_auteur_mais_pas_le_navigateur(self):
        self.creer()
        row = self.db.suivi.docs[0]
        self.assertEqual((row["created_by"], row["updated_by"]), ("S01", "S01"))
        self.assertEqual(row["created_at"], row["updated_at"])
        for c in (self.adm, self.ali):
            suivi = c.get("/api/data").get_json()["suivi"]
            self.assertEqual(set(suivi[0]), {"id", "date_jour", "Delegation", "ZDA", "Interviewer", "nbre_Entretien"})

    def test_creation_par_l_administrateur(self):
        r = self.adm.post("/api/affectation", json={"Jour": "2026-11-05", "Delegation": "Nabeul", "Secteur": "S1", "ZDA": 102, "Supervisor": "Sami"})
        self.assertEqual(r.status_code, 200)
        (e,) = self.journal()
        self.assertEqual((e["actor"], e["role"], e["sheet"], e["after"]["Supervisor"]), ("admin", "admin", "affectation", "Sami"))

    def test_saisie_groupee_une_entree_par_ligne_et_un_lot(self):
        r = self.ali.post("/api/suivi/multi", json={"date_jour": "2026-11-05", "Delegation": "Nabeul", "ZDA": 101,
                                                    "lignes": [{"Interviewer": "Enq1", "nbre_Entretien": 3}, {"Interviewer": "Enq3", "nbre_Entretien": 5}]})
        self.assertEqual(r.status_code, 200, r.get_json())
        j = self.journal()
        self.assertEqual(sorted(e["after"]["Interviewer"] for e in j), ["Enq1", "Enq3"])
        self.assertEqual(len({e["batch"] for e in j}), 1)
        self.assertEqual({e["actor"] for e in j}, {"S01"})
        self.assertTrue(all(d["created_by"] == "S01" for d in self.db.suivi.docs))

    def test_affectation_groupee(self):
        r = self.adm.post("/api/affectation/multi", json={"Jour": "2026-11-05", "Delegation": "Nabeul", "Secteur": "S1", "Supervisor": "Ali", "zda": [101, 102]})
        self.assertEqual(r.status_code, 200, r.get_json())
        j = self.journal()
        self.assertEqual((len(j), len({e["batch"] for e in j}), {e["sheet"] for e in j}), (2, 1, {"affectation"}))


class Modification(Audit):
    def test_seuls_les_champs_modifies_sont_journalises(self):
        rid = self.creer()
        r = self.ali.put(f"/api/suivi/{rid}", json=self.ligne(nbre_Entretien=9))
        self.assertEqual(r.status_code, 200)
        e = self.journal()[-1]
        self.assertEqual((e["action"], e["changes"]), ("update", {"nbre_Entretien": [4, 9]}))
        row = self.db.suivi.docs[0]
        self.assertEqual((row["nbre_Entretien"], row["created_by"], row["updated_by"]), (9, "S01", "S01"))

    def test_chaine_de_modifications(self):   # l'instantané « avant » est celui de la modification précédente
        rid = self.creer()
        self.ali.put(f"/api/suivi/{rid}", json=self.ligne(nbre_Entretien=9))
        self.ali.put(f"/api/suivi/{rid}", json=self.ligne(nbre_Entretien=12, date_jour="2026-11-06"))
        self.assertEqual(self.journal()[-1]["changes"], {"date_jour": ["2026-11-05", "2026-11-06"], "nbre_Entretien": [9, 12]})

    def test_modification_sans_changement_ne_laisse_pas_de_trace(self):
        rid = self.creer()
        self.ali.put(f"/api/suivi/{rid}", json=self.ligne())
        self.assertEqual(len(self.journal()), 1)

    def test_l_administrateur_modifie_la_ligne_d_un_superviseur(self):
        rid = self.creer()
        self.adm.put(f"/api/suivi/{rid}", json=self.ligne(nbre_Entretien=7))
        e = self.journal()[-1]
        self.assertEqual((e["actor"], e["role"]), ("admin", "admin"))
        row = self.db.suivi.docs[0]
        self.assertEqual((row["created_by"], row["updated_by"]), ("S01", "admin"))   # l'auteur d'origine est conservé

    def test_ligne_inexistante(self):
        r = self.adm.put("/api/suivi/" + "0" * 24, json=self.ligne())
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.journal(), [])


class Suppression(Audit):
    def test_la_ligne_supprimee_est_conservee_dans_le_journal(self):
        rid = self.creer()
        self.assertEqual(self.ali.delete(f"/api/suivi/{rid}", headers=JSON).status_code, 200)
        e = self.journal()[-1]
        self.assertEqual((e["action"], e["ref"], e["actor"]), ("delete", rid, "S01"))
        self.assertEqual(e["before"], {"date_jour": "2026-11-05", "Delegation": "Nabeul", "ZDA": 101, "Interviewer": "Enq1", "nbre_Entretien": 4})
        self.assertEqual(self.db.suivi.docs, [])

    def test_supprimer_deux_fois_reste_sans_erreur_et_sans_doublon(self):
        rid = self.creer()
        self.ali.delete(f"/api/suivi/{rid}", headers=JSON)
        self.assertEqual(self.ali.delete(f"/api/suivi/{rid}", headers=JSON).status_code in (200, 403), True)
        self.assertEqual(len([e for e in self.journal() if e["action"] == "delete"]), 1)


class RienNEstJournalisePourUnRefus(Audit):
    def test_refus_et_erreurs(self):
        rid = self.creer()                                   # 1 entrée
        sami = self.app.test_client()
        self.login(sami, *SAMI)
        self.assertEqual(sami.put(f"/api/suivi/{rid}", json=self.ligne()).status_code, 403)       # ligne d'un autre superviseur
        self.assertEqual(sami.delete(f"/api/suivi/{rid}", headers=JSON).status_code, 403)
        self.assertEqual(self.ali.post("/api/suivi", json=self.ligne(date_jour="2062-01-01")).status_code, 400)   # validation
        self.assertEqual(self.ali.post("/api/suivi", json=self.ligne()).status_code, 400)          # doublon
        self.assertEqual(self.ali.post("/api/suivi/multi", json={"date_jour": "2026-11-05", "Delegation": "Nabeul", "ZDA": 101,
                                                                 "lignes": [{"Interviewer": "Enq3", "nbre_Entretien": 1}, {"Interviewer": "Inconnu", "nbre_Entretien": 1}]}).status_code, 400)
        self.assertEqual(len(self.journal()), 1)             # seule la création initiale

    def test_observateur_et_anonyme_n_ecrivent_pas(self):
        o = self.adm.post("/api/observers", json={"nom": "Visiteur"}).get_json()
        obs = self.app.test_client()
        self.login(obs, o["code"], o["password"])
        self.assertEqual(obs.post("/api/suivi", json=self.ligne()).status_code, 403)
        self.assertEqual(self.app.test_client().post("/api/suivi", json=self.ligne()).status_code, 401)
        self.assertEqual(self.journal(), [])


class Consultation(Audit):
    def peupler(self):
        a = self.creer()
        self.creer(ZDA=101, Interviewer="Enq3", nbre_Entretien=2)
        self.ali.put(f"/api/suivi/{a}", json=self.ligne(nbre_Entretien=9))
        self.adm.post("/api/affectation", json={"Jour": "2026-11-05", "Delegation": "Nabeul", "Secteur": "S1", "ZDA": 102, "Supervisor": "Sami"})
        self.ali.delete(f"/api/suivi/{a}", headers=JSON)
        return a

    def test_reserve_a_l_administrateur(self):
        self.creer()
        self.assertEqual(self.ali.get("/api/audit").status_code, 403)
        self.assertEqual(self.app.test_client().get("/api/audit").status_code, 401)
        o = self.adm.post("/api/observers", json={"nom": "Visiteur"}).get_json()
        obs = self.app.test_client()
        self.login(obs, o["code"], o["password"])
        self.assertEqual(obs.get("/api/audit").status_code, 403)
        self.assertEqual(self.adm.get("/api/audit").status_code, 200)

    def test_plus_recent_d_abord_et_format(self):
        self.peupler()
        j = self.adm.get("/api/audit").get_json()
        self.assertEqual([e["action"] for e in j["items"]], ["delete", "create", "update", "create", "create"])
        self.assertIsNone(j["next"])
        e = j["items"][0]
        self.assertEqual((e["at"], e["actor"], e["sheet"]), ("2026-11-15T12:00:00Z", "S01", "suivi"))
        self.assertIn("before", e)

    def test_filtres(self):
        a = self.peupler()
        get = lambda **q: self.adm.get("/api/audit", query_string=q).get_json()["items"]  # noqa: E731
        self.assertEqual({e["sheet"] for e in get(sheet="affectation")}, {"affectation"})
        self.assertEqual([e["action"] for e in get(action="update")], ["update"])
        self.assertEqual({e["actor"] for e in get(actor="admin")}, {"admin"})
        self.assertEqual([e["action"] for e in get(ref=a)], ["delete", "update", "create"])   # historique complet d'une ligne
        self.assertEqual(get(sheet="n'importe quoi", action="x"), get())                       # valeurs inconnues ignorées

    def test_pagination(self):
        self.peupler()
        p1 = self.adm.get("/api/audit", query_string={"limit": 2}).get_json()
        self.assertEqual(len(p1["items"]), 2)
        self.assertTrue(p1["next"])
        p2 = self.adm.get("/api/audit", query_string={"limit": 2, "before": p1["next"]}).get_json()
        p3 = self.adm.get("/api/audit", query_string={"limit": 2, "before": p2["next"]}).get_json()
        ids = [e["id"] for p in (p1, p2, p3) for e in p["items"]]
        self.assertEqual((len(ids), len(set(ids)), p3["next"]), (5, 5, None))
        self.assertEqual(self.adm.get("/api/audit", query_string={"before": "pas-un-id"}).status_code, 404)

    def test_limites(self):
        self.peupler()
        self.assertEqual(len(self.adm.get("/api/audit", query_string={"limit": 0}).get_json()["items"]), 1)
        self.assertEqual(len(self.adm.get("/api/audit", query_string={"limit": "abc"}).get_json()["items"]), 5)
        self.assertEqual(len(self.adm.get("/api/audit", query_string={"limit": 10**9}).get_json()["items"]), 5)

    def test_filtre_jamais_interprete_comme_operateur_mongodb(self):
        self.peupler()
        j = self.adm.get("/api/audit", query_string={"actor": '{"$ne": "x"}'}).get_json()
        self.assertEqual(j["items"], [])
        self.assertEqual(self.adm.get("/api/audit?actor[$ne]=x").get_json()["items"].__len__(), 5)   # paramètre inconnu : ignoré


class PanneDuJournal(Audit):
    def test_la_saisie_reste_enregistree_et_l_entree_va_dans_les_journaux(self):
        with mock.patch.object(self.db.audit, "insert_many", side_effect=PyMongoError("panne")):
            with self.assertLogs(self.app.logger, "ERROR") as cm:
                r = self.ali.post("/api/suivi", json=self.ligne())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.db.suivi.docs), 1)                  # la saisie n'est pas perdue
        sortie = cm.output[0]
        self.assertIn("audit_ecriture_echec", sortie)
        payload = json.loads(sortie[sortie.index("entrees=") + len("entrees="):])
        self.assertEqual((payload[0]["actor"], payload[0]["after"]["ZDA"]), ("S01", 101))   # l'entrée complète est récupérable


class Export(Audit):
    def test_feuille_journal(self):
        from openpyxl import load_workbook
        a = self.creer()
        self.ali.put(f"/api/suivi/{a}", json=self.ligne(nbre_Entretien=9))
        r = self.adm.get("/api/export")
        wb = load_workbook(io.BytesIO(r.data))
        ws = wb["Journal"]
        lignes = list(ws.iter_rows(values_only=True))
        self.assertEqual(lignes[0][:4], ("Date (heure de Tunis)", "Compte", "Nom", "Action"))
        self.assertEqual(lignes[1][:6], ("15/11/2026 13:00:00", "S01", "Ali", "Modification", "suivi", a))   # UTC+1 : heure de Tunis
        self.assertEqual(lignes[1][6], "nbre_Entretien : 4 → 9")
        self.assertEqual(lignes[2][3], "Création")
        self.assertIn("ZDA=101", lignes[2][6])
        # les feuilles de données ne contiennent pas les champs techniques
        self.assertNotIn("created_by", [c.value for c in wb["suivi"][1]])


class Index(unittest.TestCase):
    def test_index_du_journal(self):
        from rga import db as rdb
        vus = []

        class Coll:
            def __init__(self, n): self.n = n
            def create_index(self, keys, **k): vus.append((self.n, k.get("name")))

        class Base_:
            def __getattr__(self, n): return Coll(n)

        rdb.ensure_indexes(Base_())
        self.assertIn(("audit", "idx_audit_ref"), vus)
        self.assertIn(("audit", "idx_audit_actor"), vus)


if __name__ == "__main__":
    unittest.main()
