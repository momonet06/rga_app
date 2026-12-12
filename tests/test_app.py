"""Tests de l'application : sécurité (session 5 min), SEO, droits, configuration.

Lancer :  python -m unittest discover -s tests -t .
"""
import datetime as dt
from collections import Counter
import os
import gzip
import re
import unittest
from unittest import mock

try:
    import pymongo  # noqa: F401
except ImportError:   # environnement sans MongoDB : on utilise le faux en mémoire
    from tests import fakes
    fakes.install()

from pymongo.errors import BulkWriteError, DuplicateKeyError
from werkzeug.security import generate_password_hash

from rga import clock, create_app
from rga.config import Settings, read_dotenv

ENV = {"DEV": "1", "APP_PASSWORD": "motdepasse-admin-12", "SECRET_KEY": "k" * 40, "PUBLIC_URL": "https://exemple.test"}
JSON = {"Content-Type": "application/json"}
NOW_TEST = 1_794_744_000.0   # 15/11/2026 12:00 UTC : horloge réaliste (les dates de saisie ne peuvent pas être dans le futur)


def seed(db):
    db.delegations.insert_one({"code": "D1", "nom": "Nabeul"})
    db.sectors.insert_one({"deleg": "D1", "code": "S1", "nom": "Secteur 1"})
    db.zda.insert_one({"sect": "S1", "code": 101, "expl": 50})
    db.zda.insert_one({"sect": "S1", "code": 102, "expl": 30})
    db.supervisors.insert_one({"code": "S01", "nom": "Ali", "email": "", "gsm": ""})
    db.supervisors.insert_one({"code": "S02", "nom": "Sami", "email": "", "gsm": ""})
    db.interviewers.insert_one({"code_s": "S01", "code": "E1", "nom": "Enq1"})
    db.interviewers.insert_one({"code_s": "S02", "code": "E2", "nom": "Enq2"})
    day = dt.datetime(2026, 11, 1)
    db.affectation.insert_one({"Jour": day, "Delegation": "Nabeul", "Secteur": "Secteur 1", "ZDA": 101, "Supervisor": "Ali"})
    db.affectation.insert_one({"Jour": day, "Delegation": "Nabeul", "Secteur": "Secteur 1", "ZDA": 102, "Supervisor": "Sami"})
    db.users.insert_one({"code": "S01", "hash": generate_password_hash("passe-ali-123")})
    db.users.insert_one({"code": "S02", "hash": generate_password_hash("passe-sami-123")})


class Base(unittest.TestCase):
    env = ENV

    def setUp(self):
        self.t = NOW_TEST
        p = mock.patch.object(clock, "now", lambda: self.t)
        p.start()
        self.addCleanup(p.stop)
        s = mock.patch("time.sleep")
        s.start()
        self.addCleanup(s.stop)
        self.app = create_app(dict(self.env), dotenv=False)
        self.db = self.app.extensions["rga.db"]
        seed(self.db)
        self.c = self.app.test_client()

    def login(self, c=None, login="admin", pw="motdepasse-admin-12"):
        return (c or self.c).post("/api/login", json={"login": login, "password": pw})


class SessionTests(Base):
    def test_login_returns_idle_settings(self):
        r = self.login()
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertEqual((j["idle_max"], j["idle_ttl"]), (300, 300))
        self.assertEqual(j["contact"]["name"], "Jhinaoui Med")   # coordonnées visibles seulement connecté

    def test_wrong_password(self):
        self.assertEqual(self.login(pw="mauvais").status_code, 401)

    def test_expires_after_5_minutes_of_inactivity(self):
        self.login()
        self.t += 299
        self.assertEqual(self.c.get("/api/data").status_code, 200)   # activité : repousse l'échéance
        self.t += 299
        self.assertEqual(self.c.get("/api/data").status_code, 200)
        self.t += 301                                                 # 5 min 01 s sans requête
        r = self.c.get("/api/data")
        self.assertEqual(r.status_code, 401)
        self.assertTrue(r.get_json()["expired"])
        self.assertEqual(self.c.get("/api/data").status_code, 401)    # et la session est bien détruite

    def test_session_status_is_read_only(self):
        self.login()
        self.t += 200
        j = self.c.get("/api/session").get_json()
        self.assertEqual(j["idle_ttl"], 100)
        self.t += 101                                                 # /api/session n'a pas prolongé
        self.assertEqual(self.c.get("/api/data").status_code, 401)

    def test_session_status_reports_expiry(self):
        self.login()
        self.t += 301
        j = self.c.get("/api/session").get_json()
        self.assertFalse(j["ok"])
        self.assertTrue(j["expired"])

    def test_ping_extends_session(self):
        self.login()
        for _ in range(5):
            self.t += 250
            self.assertEqual(self.c.post("/api/ping", json={}).status_code, 200)
        self.assertEqual(self.c.get("/api/data").status_code, 200)    # 1250 s écoulées, toujours connecté

    def test_ping_requires_login(self):
        self.assertEqual(self.c.post("/api/ping", json={}).status_code, 401)

    def test_absolute_lifetime(self):
        app = create_app(dict(ENV, SESSION_MAX_SECONDS="1000"), dotenv=False)
        seed(app.extensions["rga.db"])
        c = app.test_client()
        self.login(c)
        for _ in range(4):
            self.t += 240
            self.assertEqual(c.get("/api/data").status_code, 200)     # actif en continu…
        self.t += 100                                                 # …mais 1060 s > durée absolue
        self.assertEqual(c.get("/api/data").status_code, 401)

    def test_logout(self):
        self.login()
        self.c.post("/api/logout", json={})
        self.assertEqual(self.c.get("/api/data").status_code, 401)

    def test_login_throttle(self):
        for _ in range(5):
            self.assertEqual(self.login(pw="x").status_code, 401)
        r = self.login()                                              # même le bon mot de passe est refusé
        self.assertEqual(r.status_code, 429)
        self.assertIn("Retry-After", r.headers)
        self.t += 301
        self.assertEqual(self.login().status_code, 200)

    def test_throttle_not_bypassed_by_valid_login_of_another_account(self):
        # avant : 4 essais sur admin + une connexion valide d'un autre compte remettaient le compteur à zéro
        for _ in range(4):
            self.assertEqual(self.login(pw="x").status_code, 401)
        self.assertEqual(self.login(login="S01", pw="passe-ali-123").status_code, 200)   # ne doit rien remettre à zéro
        self.assertEqual(self.login(pw="x").status_code, 401)                            # 5e échec sur (ip, admin)
        self.assertEqual(self.login(pw="x").status_code, 429)                            # verrouillé
        self.assertEqual(self.login().status_code, 429)                                  # même avec le bon mot de passe
        self.assertEqual(self.login(login="S02", pw="passe-sami-123").status_code, 200)  # les autres comptes restent utilisables

    def test_account_lock_across_ips(self):
        for i in range(20):
            c = self.app.test_client()
            r = c.post("/api/login", json={"login": "admin", "password": "x"}, environ_overrides={"REMOTE_ADDR": f"10.0.0.{i}"})
            self.assertEqual(r.status_code, 401)
        c = self.app.test_client()
        r = c.post("/api/login", json={"login": "admin", "password": "motdepasse-admin-12"},
                   environ_overrides={"REMOTE_ADDR": "10.9.9.9"})
        self.assertEqual(r.status_code, 429)   # verrou du compte, même depuis une IP neuve

    def test_failed_login_does_not_sleep(self):
        with mock.patch("time.sleep") as sl:
            self.login(pw="x")
        sl.assert_not_called()

    def test_unexpected_valueerror_is_not_leaked(self):
        @self.app.get("/api/_boom")
        def boom():
            raise ValueError("détail interne secret")
        self.app.config["PROPAGATE_EXCEPTIONS"] = False
        r = self.c.get("/api/_boom")
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("secret", r.get_data(as_text=True))

    def test_session_cookie_does_not_leak_password_hash(self):
        self.login(login="S01", pw="passe-ali-123")
        with self.c.session_transaction() as s:
            h = self.db.users.find_one({"code": "S01"})["hash"]
            self.assertEqual(len(s["pv"]), 16)
            self.assertNotEqual(s["pv"], h[-16:])


class CsrfTests(Base):
    def test_form_post_rejected(self):
        r = self.c.post("/api/login", data={"login": "admin", "password": "x"})
        self.assertEqual(r.status_code, 403)

    def test_foreign_origin_rejected(self):
        r = self.c.post("/api/login", json={"login": "admin", "password": "x"}, headers={"Origin": "https://evil.test"})
        self.assertEqual(r.status_code, 403)

    def test_cross_site_fetch_metadata_rejected(self):
        r = self.c.post("/api/login", json={}, headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status_code, 403)

    def test_delete_without_json_content_type_rejected(self):
        self.login()
        self.assertEqual(self.c.delete("/api/users/S02").status_code, 403)

    def test_same_origin_ok(self):
        r = self.c.post("/api/login", json={"login": "admin", "password": "motdepasse-admin-12"},
                        headers={"Origin": "http://localhost"})
        self.assertEqual(r.status_code, 200)


class RightsTests(Base):
    def setUp(self):
        super().setUp()
        self.sup = self.app.test_client()
        self.login(self.sup, "S01", "passe-ali-123")

    def test_supervisor_sees_only_own_scope(self):
        j = self.sup.get("/api/data").get_json()
        self.assertEqual([a["ZDA"] for a in j["affectation"]], [101])
        self.assertEqual([z["code"] for z in j["ref"]["zda"]], [101])
        self.assertEqual([i["code"] for i in j["ref"]["interviewers"]], ["E1"])

    def test_supervisor_gets_delegation_zda_totals_without_other_supervisors_zda(self):
        j = self.sup.get("/api/data").get_json()
        # Nabeul compte 2 ZDA (101 pour Ali, 102 pour Sami) : Ali voit le total, mais pas la ZDA 102.
        self.assertEqual(j["ref"]["zda_par_deleg"], {"D1": 2})
        self.assertEqual([z["code"] for z in j["ref"]["zda"]], [101])
        self.assertNotIn(102, [z["code"] for z in j["ref"]["zda"]])
        self.assertNotIn("102", str(j["affectation"]))

    def test_admin_data_has_no_delegation_totals_field(self):
        self.login(self.c, "admin", "motdepasse-admin-12")
        j = self.c.get("/api/data").get_json()
        self.assertNotIn("zda_par_deleg", j["ref"])
        self.assertEqual(len(j["ref"]["zda"]), 2)

    def test_supervisor_login_is_case_insensitive(self):
        self.assertEqual(self.login(self.app.test_client(), "s01", "passe-ali-123").status_code, 200)

    def row(self, zda=101, who="Enq1"):
        return {"date_jour": "2026-11-02", "Delegation": "Nabeul", "ZDA": zda, "Interviewer": who, "nbre_Entretien": 4}

    def test_add_edit_delete_own_zda(self):
        r = self.sup.post("/api/suivi", json=self.row())
        self.assertEqual(r.status_code, 200)
        rid = r.get_json()["id"]
        self.assertEqual(self.sup.put(f"/api/suivi/{rid}", json=self.row()).status_code, 200)
        self.assertEqual(self.sup.delete(f"/api/suivi/{rid}", headers=JSON).status_code, 200)

    def test_cannot_use_other_supervisors_zda_or_interviewer(self):
        self.assertEqual(self.sup.post("/api/suivi", json=self.row(zda=102)).status_code, 400)
        self.assertEqual(self.sup.post("/api/suivi", json=self.row(who="Enq2")).status_code, 400)

    def multi(self, lignes, zda=101):
        return {"date_jour": "2026-11-02", "Delegation": "Nabeul", "ZDA": zda, "lignes": lignes}

    def test_multi_entry_adds_one_row_per_interviewer(self):
        self.db.interviewers.insert_one({"code_s": "S01", "code": "E3", "nom": "Enq3"})
        r = self.sup.post("/api/suivi/multi", json=self.multi([
            {"Interviewer": "Enq1", "nbre_Entretien": 4}, {"Interviewer": "Enq3", "nbre_Entretien": 7}]))
        self.assertEqual((r.status_code, r.get_json()["n"]), (200, 2))
        rows = self.sup.get("/api/data").get_json()["suivi"]
        self.assertEqual(sorted((x["Interviewer"], x["nbre_Entretien"], x["ZDA"], x["date_jour"]) for x in rows),
                         [("Enq1", 4, 101, "2026-11-02"), ("Enq3", 7, 101, "2026-11-02")])

    def test_multi_entry_is_all_or_nothing(self):
        r = self.sup.post("/api/suivi/multi", json=self.multi([
            {"Interviewer": "Enq1", "nbre_Entretien": 4}, {"Interviewer": "Enq2", "nbre_Entretien": 1}]))   # Enq2 = autre superviseur
        self.assertEqual(r.status_code, 400)
        self.assertIn("Ligne 2", r.get_json()["error"])
        self.assertEqual(self.db.suivi.count_documents({}), 0)

    def test_multi_entry_rejects_duplicates_empty_and_foreign_zda(self):
        dup = [{"Interviewer": "Enq1", "nbre_Entretien": 1}, {"Interviewer": "enq1", "nbre_Entretien": 2}]
        self.assertEqual(self.sup.post("/api/suivi/multi", json=self.multi(dup)).status_code, 400)
        self.assertEqual(self.sup.post("/api/suivi/multi", json=self.multi([])).status_code, 400)
        self.assertEqual(self.sup.post("/api/suivi/multi", json={"date_jour": "2026-11-02"}).status_code, 400)
        self.assertEqual(self.sup.post("/api/suivi/multi", json=self.multi([{"Interviewer": "Enq1", "nbre_Entretien": -1}])).status_code, 400)
        self.assertEqual(self.sup.post("/api/suivi/multi", json=self.multi([{"Interviewer": "Enq1", "nbre_Entretien": 1}], zda=102)).status_code, 400)
        self.assertEqual(self.sup.post("/api/suivi/multi", json=self.multi(["x"])).status_code, 400)
        self.assertEqual(self.db.suivi.count_documents({}), 0)

    def test_multi_entry_requires_login_and_admin_can_use_it(self):
        self.assertEqual(self.app.test_client().post("/api/suivi/multi", json=self.multi([])).status_code, 401)
        adm = self.app.test_client()
        self.login(adm)
        r = adm.post("/api/suivi/multi", json=self.multi([{"Interviewer": "Enq2", "nbre_Entretien": 3}], zda=102))
        self.assertEqual(r.status_code, 200)

    # --- une seule saisie par enquêteur, par date et par ZDA ---------------------------------------------------

    def test_single_entry_per_interviewer_date_and_zda(self):
        self.assertEqual(self.sup.post("/api/suivi", json=self.row()).status_code, 200)
        for who in ("Enq1", " Enq1 "):   # même enquêteur (les espaces superflus sont ignorés)
            r = self.sup.post("/api/suivi", json=self.row(who=who))
            self.assertEqual(r.status_code, 400)
            self.assertIn("existe déjà", r.get_json()["error"])
        self.assertEqual(self.db.suivi.count_documents({}), 1)

    def test_same_interviewer_allowed_on_another_date_or_zda(self):
        self.assertEqual(self.sup.post("/api/suivi", json=self.row()).status_code, 200)
        autre_jour = dict(self.row(), date_jour="2026-11-03")
        self.assertEqual(self.sup.post("/api/suivi", json=autre_jour).status_code, 200)
        self.db.affectation.insert_one({"Jour": dt.datetime(2026, 11, 1), "Delegation": "Nabeul", "Secteur": "Secteur 1",
                                        "ZDA": 103, "Supervisor": "Ali"})
        self.assertEqual(self.sup.post("/api/suivi", json=self.row(zda=103)).status_code, 200)
        self.assertEqual(self.db.suivi.count_documents({}), 3)

    def test_multi_entry_rejects_existing_entry_and_writes_nothing(self):
        self.db.interviewers.insert_one({"code_s": "S01", "code": "E3", "nom": "Enq3"})
        self.assertEqual(self.sup.post("/api/suivi", json=self.row(who="Enq3")).status_code, 200)
        r = self.sup.post("/api/suivi/multi", json=self.multi([
            {"Interviewer": "Enq1", "nbre_Entretien": 4}, {"Interviewer": "Enq3", "nbre_Entretien": 2}]))
        self.assertEqual(r.status_code, 400)
        self.assertIn("Ligne 2", r.get_json()["error"])
        self.assertIn("Enq3", r.get_json()["error"])
        self.assertEqual(self.db.suivi.count_documents({}), 1)   # Enq1 n'a pas été écrit non plus

    def test_edit_cannot_create_a_duplicate(self):
        self.db.interviewers.insert_one({"code_s": "S01", "code": "E3", "nom": "Enq3"})
        self.sup.post("/api/suivi", json=self.row(who="Enq1"))
        rid = self.sup.post("/api/suivi", json=self.row(who="Enq3")).get_json()["id"]
        r = self.sup.put(f"/api/suivi/{rid}", json=self.row(who="Enq1"))   # Enq3 -> Enq1 : doublon
        self.assertEqual(r.status_code, 400)
        self.assertIn("existe déjà", r.get_json()["error"])
        self.assertEqual(self.sup.put(f"/api/suivi/{rid}", json=dict(self.row(who="Enq3"), nbre_Entretien=9)).status_code, 200)

    def test_concurrent_duplicate_is_reported_as_a_normal_error(self):
        """L'index unique rattrape une saisie simultanée passée entre la vérification et l'écriture."""
        coll = type(self.db.suivi)
        with mock.patch.object(coll, "insert_one", side_effect=DuplicateKeyError("E11000")):
            r = self.sup.post("/api/suivi", json=self.row())
        self.assertEqual((r.status_code, "existe déjà" in r.get_json()["error"]), (400, True))
        self.db.interviewers.insert_one({"code_s": "S01", "code": "E3", "nom": "Enq3"})
        real = coll.insert_many

        def partial(coll_, docs, *a, **k):   # la 1re ligne passe, la 2e heurte l'index unique
            real(coll_, docs[:1])
            raise BulkWriteError({"nInserted": 1, "writeErrors": [{"code": 11000}]})
        with mock.patch.object(coll, "insert_many", partial):
            r = self.sup.post("/api/suivi/multi", json=self.multi([
                {"Interviewer": "Enq1", "nbre_Entretien": 1}, {"Interviewer": "Enq3", "nbre_Entretien": 2}]))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.db.suivi.count_documents({}), 0)   # tout ou rien

    def test_cannot_touch_foreign_row_or_affectation(self):
        adm = self.app.test_client()
        self.login(adm)
        rid = adm.post("/api/suivi", json=self.row(zda=102, who="Enq2")).get_json()["id"]
        self.assertEqual(self.sup.delete(f"/api/suivi/{rid}", headers=JSON).status_code, 403)
        self.assertEqual(self.sup.put(f"/api/suivi/{rid}", json=self.row()).status_code, 403)
        self.assertEqual(self.sup.post("/api/affectation", json={}).status_code, 403)

    def test_supervisor_cannot_use_admin_endpoints(self):
        self.assertEqual(self.sup.get("/api/users").status_code, 403)
        self.assertEqual(self.sup.get("/api/export").status_code, 403)

    def test_invalid_input(self):
        self.assertEqual(self.sup.post("/api/suivi", json={"x": 1}).status_code, 400)
        self.assertEqual(self.sup.post("/api/nimporte", json={}).status_code, 404)
        self.assertEqual(self.sup.delete("/api/suivi/pas-un-id", headers=JSON).status_code, 404)

    def test_password_change_invalidates_other_sessions(self):
        other = self.app.test_client()
        self.login(other, "S01", "passe-ali-123")
        r = self.sup.post("/api/profile/password", json={"current": "passe-ali-123", "new": "nouveau-passe-9"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.sup.get("/api/data").status_code, 200)     # session courante conservée
        self.assertEqual(other.get("/api/data").status_code, 401)        # l'autre est révoquée

    def test_admin_reset_revokes_supervisor_session(self):
        adm = self.app.test_client()
        self.login(adm)
        r = adm.post("/api/users/S01/password", json={"password": "reinit-12345"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.sup.get("/api/data").status_code, 401)
        self.assertEqual(adm.delete("/api/users/S02", headers=JSON).status_code, 200)

    def test_temporary_password_must_be_changed_before_anything_else(self):
        adm = self.app.test_client()
        self.login(adm)
        r = adm.post("/api/users/S01/password", json={"password": "temporaire-12"})
        self.assertTrue(r.get_json()["must_change"])
        c = self.app.test_client()
        j = self.login(c, "S01", "temporaire-12").get_json()
        self.assertTrue(j["must_change"])
        r = c.get("/api/data")                                            # bloqué côté serveur
        self.assertEqual((r.status_code, r.get_json().get("must_change")), (403, True))
        self.assertEqual(c.post("/api/suivi", json=self.row()).status_code, 403)
        self.assertEqual(c.post("/api/ping", json={}).status_code, 200)   # le sondage de session reste permis
        r = c.post("/api/profile/password", json={"current": "temporaire-12", "new": "mon-vrai-passe-9"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(c.get("/api/data").status_code, 200)             # débloqué sans se reconnecter
        self.assertFalse(c.get("/api/session").get_json()["must_change"])
        j = self.login(self.app.test_client(), "S01", "mon-vrai-passe-9").get_json()
        self.assertFalse(j["must_change"])

    def test_normal_account_is_not_forced_to_change(self):
        self.assertFalse(self.login(self.app.test_client(), "S01", "passe-ali-123").get_json()["must_change"])

    def test_data_payload_is_cached_per_revision_and_scope(self):
        from rga.routes import data_routes
        adm = self.app.test_client()
        self.login(adm)
        with mock.patch.object(data_routes, "read_rows", wraps=data_routes.read_rows) as rr:
            a1 = adm.get("/api/data").get_json()
            adm.get("/api/data")
            adm.get("/api/data")
            self.assertEqual(rr.call_count, 2)                 # 2 collections lues une seule fois pour 3 requêtes
            s1 = self.sup.get("/api/data").get_json()          # autre périmètre : pas de fuite depuis le cache de l'admin
            self.assertEqual(rr.call_count, 4)
        self.assertEqual(len(a1["ref"]["supervisors"]), 2)
        self.assertEqual([x["code"] for x in s1["ref"]["supervisors"]], ["S01"])
        r = self.sup.post("/api/suivi", json=self.row())       # écriture : la révision change, le cache est contourné
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(adm.get("/api/data").get_json()["suivi"]), 1)
        self.assertEqual(len(self.sup.get("/api/data").get_json()["suivi"]), 1)

    def test_payload_cache_expires(self):
        from rga.cache import PayloadCache
        c = PayloadCache(ttl=60)
        with mock.patch("time.monotonic", return_value=100.0):
            c.put("k", b"v")
            self.assertEqual(c.get("k"), b"v")
        with mock.patch("time.monotonic", return_value=161.0):
            self.assertIsNone(c.get("k"))


class AdminTests(Base):
    def test_export_xlsx_and_users(self):
        self.login()
        r = self.c.get("/api/export")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data.startswith(b"PK"))
        users = self.c.get("/api/users").get_json()
        self.assertEqual({u["code"] for u in users}, {"S01", "S02"})


class PresenceTests(Base):
    def rows(self):
        j = self.c.get("/api/presence").get_json()
        return {r["code"]: r for r in j["superviseurs"]}

    def test_requires_admin(self):
        self.assertEqual(self.c.get("/api/presence").status_code, 401)
        sup = self.app.test_client()
        self.login(sup, "S01", "passe-ali-123")
        self.assertEqual(sup.get("/api/presence").status_code, 403)

    def test_never_connected_supervisors_are_offline(self):
        self.login()
        r = self.rows()
        self.assertEqual(set(r), {"S01", "S02"})
        self.assertFalse(r["S01"]["en_ligne"])
        self.assertIsNone(r["S01"]["last_seen"])

    def test_login_marks_online_with_last_access(self):
        sup = self.app.test_client()
        self.login(sup, "S01", "passe-ali-123")
        self.login()
        r = self.rows()
        self.assertTrue(r["S01"]["en_ligne"])
        self.assertEqual((r["S01"]["last_login"], r["S01"]["last_seen"]), (self.t, self.t))
        self.assertFalse(r["S02"]["en_ligne"])
        self.assertEqual(self.c.get("/api/presence").get_json()["superviseurs"][0]["code"], "S01")   # en ligne d'abord

    def test_activity_updates_last_access_but_is_throttled(self):
        sup = self.app.test_client()
        self.login(sup, "S01", "passe-ali-123")
        self.login()
        t0 = self.t
        self.t += 10
        sup.get("/api/data")
        self.assertEqual(self.rows()["S01"]["last_seen"], t0)         # < 30 s : pas de nouvelle écriture
        self.t += 30
        sup.get("/api/data")
        self.assertEqual(self.rows()["S01"]["last_seen"], self.t)

    def test_offline_after_idle_timeout(self):
        sup = self.app.test_client()
        self.login(sup, "S01", "passe-ali-123")
        self.login()
        seen = self.t
        self.t += 301
        self.login()   # nouvelle session admin (l'ancienne a expiré)
        r = self.rows()["S01"]
        self.assertFalse(r["en_ligne"])
        self.assertEqual(r["last_seen"], seen)   # le dernier accès est conservé

    def test_logout_is_offline_immediately(self):
        sup = self.app.test_client()
        self.login(sup, "S01", "passe-ali-123")
        sup.post("/api/logout", headers=JSON)
        self.login()
        r = self.rows()["S01"]
        self.assertFalse(r["en_ligne"])
        self.assertIsNotNone(r["last_seen"])

    def test_polling_does_not_extend_admin_session(self):
        self.login()
        self.t += 200
        self.assertEqual(self.c.get("/api/presence").status_code, 200)
        self.t += 150   # 350 s depuis la dernière vraie activité
        self.assertEqual(self.c.get("/api/presence").status_code, 401)

    def test_disabled_account_is_not_listed(self):
        self.login()
        self.c.delete("/api/users/S02", headers=JSON)
        self.assertEqual(set(self.rows()), {"S01"})

    def test_dashboard_card_markup_is_admin_only(self):
        html = self.c.get("/").get_data(as_text=True)
        self.assertRegex(html, r'<div class="card adm" id="cpres"')
        self.assertRegex(html, r'<div class="card" id="csup" data-roles="admin observateur"')   # enquêteurs par superviseur

    def test_dates_are_displayed_in_tunisia_time(self):
        root = os.path.join(os.path.dirname(__file__), "..", "static", "js")
        core = open(os.path.join(root, "core.js"), encoding="utf-8").read()
        dash = open(os.path.join(root, "dashboard.js"), encoding="utf-8").read()
        self.assertIn('TZ="Africa/Tunis"', core)
        self.assertRegex(dash, r"const stamp=.*timeZone:TZ")

    def test_admin_gets_interviewers_with_their_supervisor_code(self):
        self.login()
        ref = self.c.get("/api/data").get_json()["ref"]
        par_sup = Counter(i["code_s"] for i in ref["interviewers"])
        self.assertEqual(par_sup, {"S01": 1, "S02": 1})


class LiveTests(Base):
    """Temps réel : /api/changes (numéro de révision + présence), sans prolonger la session."""

    def rev(self, c=None):
        return (c or self.c).get("/api/changes").get_json()["rev"]

    def test_requires_login(self):
        self.assertEqual(self.c.get("/api/changes").status_code, 401)

    def test_data_carries_the_revision(self):
        self.login()
        self.assertEqual(self.c.get("/api/data").get_json()["rev"], self.rev())

    def test_every_write_changes_the_revision(self):
        self.login()
        r0 = self.rev()
        row = {"date_jour": "2026-11-02", "Delegation": "Nabeul", "ZDA": 101, "Interviewer": "Enq1", "nbre_Entretien": 3}
        rid = self.c.post("/api/suivi", json=row).get_json()["id"]
        r1 = self.rev()
        self.assertGreater(r1, r0)
        self.assertEqual(self.c.put(f"/api/suivi/{rid}", json={**row, "nbre_Entretien": 4}).status_code, 200)
        r2 = self.rev()
        self.assertGreater(r2, r1)
        self.c.delete(f"/api/suivi/{rid}", headers=JSON)
        self.assertGreater(self.rev(), r2)

    def test_multi_entry_changes_the_revision(self):
        self.login()
        r0 = self.rev()
        r = self.c.post("/api/suivi/multi", json={"date_jour": "2026-11-02", "Delegation": "Nabeul", "ZDA": 101,
                                                   "lignes": [{"Interviewer": "Enq1", "nbre_Entretien": 2}]})
        self.assertEqual(r.status_code, 200)
        self.assertGreater(self.rev(), r0)

    def test_a_failed_write_does_not_change_the_revision(self):
        self.login()
        r0 = self.rev()
        self.assertEqual(self.c.post("/api/suivi", json={"date_jour": "nimporte quoi"}).status_code, 400)
        self.assertEqual(self.rev(), r0)

    def test_supervisor_write_is_seen_by_admin(self):
        sup = self.app.test_client()
        self.login(sup, "S01", "passe-ali-123")
        self.login()
        r0 = self.rev()
        row = {"date_jour": "2026-11-02", "Delegation": "Nabeul", "ZDA": 101, "Interviewer": "Enq1", "nbre_Entretien": 5}
        self.assertEqual(sup.post("/api/suivi", json=row).status_code, 200)
        self.assertGreater(self.rev(), r0)

    def test_presence_is_included_for_admin_only(self):
        sup = self.app.test_client()
        self.login(sup, "S01", "passe-ali-123")
        self.login()
        j = self.c.get("/api/changes?presence=1").get_json()
        self.assertEqual({r["code"] for r in j["presence"]["superviseurs"]}, {"S01", "S02"})
        self.assertNotIn("presence", self.c.get("/api/changes").get_json())          # à la demande seulement
        self.assertNotIn("presence", sup.get("/api/changes?presence=1").get_json())

    def test_polling_does_not_extend_the_session(self):
        self.login()
        self.t += 200
        self.assertEqual(self.c.get("/api/changes").status_code, 200)
        self.t += 150   # 350 s depuis la dernière vraie activité
        r = self.c.get("/api/changes")
        self.assertEqual(r.status_code, 401)
        self.assertTrue(r.get_json()["expired"])

    def test_polling_is_not_supervisor_activity(self):
        sup = self.app.test_client()
        self.login(sup, "S01", "passe-ali-123")
        seen = self.t
        self.t += 100
        self.assertEqual(sup.get("/api/changes").status_code, 200)
        self.login()
        self.assertEqual(self.c.get("/api/presence").get_json()["superviseurs"][0]["last_seen"], seen)

    def test_disabled_supervisor_is_cut_off_by_polling(self):
        sup = self.app.test_client()
        self.login(sup, "S01", "passe-ali-123")
        self.login()
        self.c.delete("/api/users/S01", headers=JSON)
        self.assertEqual(sup.get("/api/changes").status_code, 401)

    def test_live_script_is_loaded_before_main(self):
        html = self.c.get("/").get_data(as_text=True)
        self.assertLess(html.index("/static/js/live.js"), html.index("/static/js/main.js"))


class SeoAndHeadersTests(Base):
    def test_home_page_seo(self):
        r = self.c.get("/")
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn('<link rel="canonical" href="https://exemple.test/">', html)
        self.assertIn('content="https://exemple.test/static/assets/logo.png"', html)
        self.assertEqual(html.count("<h1"), 1)
        self.assertIn('<html lang="fr">', html)
        self.assertNotIn("{{", html)
        self.assertIn("après 5 minutes d’inactivité", html)
        self.assertNotIn("onclick=", html)
        self.assertEqual(r.headers["Cache-Control"], "no-cache")
        self.assertNotIn("noindex", r.headers.get("X-Robots-Tag", ""))

    def test_home_is_conditional(self):
        r = self.c.get("/")
        r2 = self.c.get("/", headers={"If-None-Match": r.headers["ETag"]})
        self.assertEqual(r2.status_code, 304)

    def test_versioned_assets_are_cached_for_a_year(self):
        html = self.c.get("/").get_data(as_text=True)
        v = re.search(r"/static/css/app\.css\?v=([0-9a-f]{10})", html).group(1)
        r = self.c.get(f"/static/css/app.css?v={v}")
        self.assertEqual(r.status_code, 200)
        self.assertIn("immutable", r.headers["Cache-Control"])
        for js in re.findall(r'src="(/static/js/[^"]+)"', html):
            self.assertEqual(self.c.get(js).status_code, 200, js)

    def test_motion_is_self_hosted_and_versioned(self):
        html = self.c.get("/").get_data(as_text=True)
        # Le moteur d'animation vient de notre domaine (CSP : script-src 'self'), jamais d'un CDN.
        m = re.search(r'src="(/static/assets/motion\.min\.js\?v=[0-9a-f]{10})"', html)
        self.assertIsNotNone(m)
        self.assertNotRegex(html, r'<script[^>]+src="https?://')
        r = self.c.get(m.group(1))
        self.assertEqual(r.status_code, 200)
        self.assertIn("immutable", r.headers["Cache-Control"])
        self.assertIn("window.Motion", r.get_data(as_text=True))
        # motion doit être chargé avant fx.js, lui-même avant main.js
        order = [html.index(x) for x in ("assets/motion.min.js", "js/core.js", "js/fx.js", "js/main.js")]
        self.assertEqual(order, sorted(order))

    def test_theme_script_is_blocking_and_before_stylesheet(self):
        html = self.c.get("/").get_data(as_text=True)
        # Appliqué avant le premier affichage (pas de flash) : script externe sans defer, placé avant la feuille de style.
        m = re.search(r'<script src="(/static/js/theme\.js\?v=[0-9a-f]{10})"></script>', html)
        self.assertIsNotNone(m)
        self.assertLess(html.index("js/theme.js"), html.index("css/app.css"))
        self.assertEqual(self.c.get(m.group(1)).status_code, 200)

    def test_theme_switch_markup_is_accessible_and_in_header(self):
        html = self.c.get("/").get_data(as_text=True)
        m = re.search(r'<button class="tsw" id="tsw"[^>]*>', html)
        self.assertIsNotNone(m)
        for attr in ('role="switch"', 'aria-checked="false"', 'aria-label="Thème sombre"'):
            self.assertIn(attr, m.group(0))
        header = html[html.index("<header"):html.index("</header>")]
        self.assertIn('id="tsw"', header)
        # à droite : après la navigation, avant le menu utilisateur
        self.assertLess(header.index("</nav>"), header.index('id="tsw"'))
        self.assertLess(header.index('id="tsw"'), header.index('id="um"'))

    def test_nav_indicator_and_menu_backdrop_markup(self):
        html = self.c.get("/").get_data(as_text=True)
        self.assertIn('class="nav-pill"', html)
        self.assertIn('aria-label="Navigation principale"', html)
        self.assertIn('id="umbd"', html)

    def test_gzip_and_conditional_static(self):
        r = self.c.get("/static/js/dashboard.js", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(r.headers.get("Content-Encoding"), "gzip")
        self.assertIn("function dash", gzip.decompress(r.data).decode())
        self.assertIn("Accept-Encoding", r.headers["Vary"])
        r2 = self.c.get("/static/js/dashboard.js", headers={"Accept-Encoding": "gzip", "If-None-Match": r.headers["ETag"]})
        self.assertEqual(r2.status_code, 304)
        plain = self.c.get("/static/js/dashboard.js")
        self.assertIsNone(plain.headers.get("Content-Encoding"))
        home = self.c.get("/", headers={"Accept-Encoding": "gzip"})
        self.assertIn("RGA 2026/2027", gzip.decompress(home.data).decode())

    def test_robots_and_sitemap(self):
        robots = self.c.get("/robots.txt").get_data(as_text=True)
        self.assertIn("Disallow: /api/", robots)
        self.assertIn("Sitemap: https://exemple.test/sitemap.xml", robots)
        xml = self.c.get("/sitemap.xml").get_data(as_text=True)
        self.assertIn("<loc>https://exemple.test/</loc>", xml)
        self.assertRegex(xml, r"<lastmod>\d{4}-\d{2}-\d{2}</lastmod>")

    def test_real_404_and_no_duplicate_page(self):
        r = self.c.get("/n-importe-quoi")
        self.assertEqual(r.status_code, 404)
        self.assertIn("noindex", r.get_data(as_text=True))
        self.assertEqual(self.c.get("/static/index.html").status_code, 404)
        r = self.c.get("/index.html")
        self.assertEqual((r.status_code, r.headers["Location"]), (301, "/"))
        self.assertEqual(self.c.get("/api/n-importe/quoi/zz").get_json(), {"error": "Inconnu"})

    def test_security_headers(self):
        r = self.c.get("/")
        csp = r.headers["Content-Security-Policy"]
        self.assertIn("script-src 'self';", csp)         # plus de script en ligne
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertEqual(r.headers["Cross-Origin-Opener-Policy"], "same-origin")
        api = self.c.get("/api/data")
        self.assertEqual(api.headers["Cache-Control"], "no-store")
        self.assertEqual(api.headers["X-Robots-Tag"], "noindex, nofollow")

    def test_healthz(self):
        r = self.c.get("/healthz")
        self.assertEqual((r.status_code, r.get_data(as_text=True)), (200, "ok"))


class ProductionTests(unittest.TestCase):
    def setUp(self):
        mock.patch.object(clock, "now", lambda: NOW_TEST).start()
        self.addCleanup(mock.patch.stopall)
        self.app = create_app(dict(ENV, DEV="", MONGO_URI="mongodb://x"), dotenv=False)
        self.c = self.app.test_client()

    def test_https_redirect_and_hsts(self):
        r = self.c.get("/", headers={"X-Forwarded-Proto": "http"})
        self.assertEqual(r.status_code, 301)
        self.assertTrue(r.headers["Location"].startswith("https://"))
        ok = self.c.get("/", headers={"X-Forwarded-Proto": "https"}, base_url="https://localhost")
        self.assertIn("Strict-Transport-Security", ok.headers)
        self.assertEqual(self.c.get("/healthz", headers={"X-Forwarded-Proto": "http"}).status_code, 200)

    def test_cookie_is_host_prefixed_and_secure(self):
        with mock.patch("time.sleep"):
            r = self.c.post("/api/login", json={"login": "admin", "password": ENV["APP_PASSWORD"]},
                            headers={"X-Forwarded-Proto": "https"}, base_url="https://localhost")
        cookies = r.headers.getlist("Set-Cookie")
        for prefix in ("__Host-rga=", "__Host-rga_dev="):   # session, et cookie « appareil connu » (device.py)
            cookie = next((c for c in cookies if c.startswith(prefix)), None)
            self.assertIsNotNone(cookie, (prefix, cookies))
            for flag in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/"):
                self.assertIn(flag, cookie)
            self.assertNotIn("Domain", cookie)

class ConfigTests(unittest.TestCase):
    def test_production_refuses_weak_config(self):
        with self.assertRaises(RuntimeError):
            Settings({"APP_PASSWORD": "court", "SECRET_KEY": "k" * 40, "MONGO_URI": "x"}, dotenv=False)
        with self.assertRaises(RuntimeError):
            Settings({"APP_PASSWORD": "x" * 12, "SECRET_KEY": "court", "MONGO_URI": "x"}, dotenv=False)
        with self.assertRaises(RuntimeError):
            Settings({"APP_PASSWORD": "x" * 12, "SECRET_KEY": "k" * 40}, dotenv=False)

    def test_secure_by_default_without_dev_flag(self):
        # sans DEV=1, quel que soit l'hébergeur : refus de démarrer sans configuration forte
        with self.assertRaises(RuntimeError):
            Settings({}, dotenv=False)
        with self.assertRaises(RuntimeError):
            Settings({"APP_PASSWORD": "changeme", "SECRET_KEY": "k" * 40, "MONGO_URI": "x"}, dotenv=False)
        self.assertTrue(Settings({"APP_PASSWORD": "x" * 12, "SECRET_KEY": "k" * 40, "MONGO_URI": "x"}, dotenv=False).production)

    def test_dev_defaults(self):
        s = Settings({"DEV": "1"}, dotenv=False)
        self.assertFalse(s.production)
        self.assertEqual((s.idle_seconds, s.mongo_uri), (300, "mongodb://localhost:27017"))

    def test_dotenv_inline_comments_are_not_values(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, ".env")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write('APP_PASSWORD=             # commentaire\nSECRET_KEY="a b#c"  # x\nMONGO_DB=rga2\n')
            v = read_dotenv(p)
        self.assertEqual(v["APP_PASSWORD"], "")
        self.assertEqual(v["SECRET_KEY"], "a b#c")
        self.assertEqual(v["MONGO_DB"], "rga2")


if __name__ == "__main__":
    unittest.main()

POLY = {"type": "Polygon", "coordinates": [[[10.7, 36.4], [10.8, 36.4], [10.8, 36.5], [10.7, 36.4]]]}
FEAT = {"type": "Feature", "properties": {"secret": "x"}, "geometry": POLY}


class CartoTests(Base):
    """Cartographie : /api/carto sert les géométries du champ `geographie` de la collection zda."""

    def geo(self, code, value):
        self.db.zda.update_one({"code": code}, {"$set": {"geographie": value}})
        self.app.extensions["rga.carto_cache"].clear()   # modification faite à la main : le cache ne la voit qu'à l'expiration du TTL

    def codes(self, c=None):
        r = (c or self.c).get("/api/carto")
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertEqual(j["type"], "FeatureCollection")
        return sorted(f["properties"]["code"] for f in j["features"])

    def test_requires_login(self):
        self.assertEqual(self.c.get("/api/carto").status_code, 401)

    def test_admin_gets_only_zda_with_a_geography_and_nothing_else(self):
        self.geo(101, FEAT)
        self.login()
        j = self.c.get("/api/carto").get_json()
        self.assertEqual(len(j["features"]), 1)
        f = j["features"][0]
        self.assertEqual(f["properties"], {"code": 101})   # les propriétés de la base ne sortent pas
        self.assertEqual(f["geometry"], POLY)

    def test_supervisor_only_gets_his_own_zda(self):
        self.geo(101, FEAT)
        self.geo(102, FEAT)
        self.login(login="S01", pw="passe-ali-123")
        self.assertEqual(self.codes(), [101])
        self.login(login="admin")
        self.assertEqual(self.codes(), [101, 102])

    def test_accepts_feature_bare_geometry_collection_and_json_text(self):
        import json
        self.geo(101, POLY)
        self.geo(102, json.dumps(FEAT))
        self.login()
        self.assertEqual(self.codes(), [101, 102])
        self.geo(101, {"type": "FeatureCollection", "features": [FEAT]})
        self.assertEqual(self.codes(), [101, 102])

    def test_unusable_geography_is_ignored(self):
        for bad in (None, "", "pas du json", 12, {}, {"type": "Feature"}, {"type": "Feature", "geometry": None},
                    {"type": "Polygon", "coordinates": []}, {"type": "Feature", "geometry": {"type": "Bidon", "coordinates": [1]}}):
            self.geo(101, bad)
            self.login()
            self.assertEqual(self.codes(), [], bad)

    def test_page_has_the_map_view_and_self_hosted_leaflet(self):
        r = self.c.get("/")
        html = r.get_data(as_text=True)
        self.assertIn('data-v="carto"', html)
        self.assertIn('id="v-carto"', html)
        self.assertLess(html.index("/static/js/carto.js"), html.index("/static/js/main.js"))
        for attr in ("data-leaflet", "data-leaflet-css"):
            m = re.search(attr + r'="(/static/assets/leaflet/[^"]+\?v=[0-9a-f]{10})"', html)
            self.assertIsNotNone(m, attr)   # Leaflet vient de notre domaine (CSP : script-src 'self'), jamais d'un CDN
            self.assertEqual(self.c.get(m.group(1)).status_code, 200)
        self.assertEqual(self.c.get("/static/assets/leaflet/images/layers.png").status_code, 200)

    def test_csp_allows_only_osm_tiles_as_external_images(self):
        csp = self.c.get("/").headers["Content-Security-Policy"]
        self.assertIn("img-src 'self' data: https://tile.openstreetmap.org;", csp)
        self.assertIn("script-src 'self';", csp)
        self.assertIn("connect-src 'self';", csp)
