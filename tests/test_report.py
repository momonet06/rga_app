"""Tests du rapport PDF d'avancement par délégation : calculs (jour / semaine / mois), droits d'accès (administrateur seul), validation, bouton."""
import datetime as dt
import unittest

from tests.test_app import Base   # installe le faux pymongo si besoin : à importer avant `rga`
from tests.test_observer import ObservateurBase

from rga import report  # noqa: E402

D = dt.date


class CalculsTests(unittest.TestCase):
    ROWS = [(D(2026, 11, 30), "Nabeul", 10), (D(2026, 12, 1), "Nabeul", 5), (D(2026, 12, 1), "Korba", 7), (D(2026, 12, 6), "Nabeul", 3), (D(2026, 12, 7), "Nabeul", 4)]

    def a(self, **k):
        return report.analyse(self.ROWS, ["Nabeul", "Korba", "Vide"], {"Nabeul": 100, "Korba": 20}, today=D(2026, 12, 8), **k)

    def test_totaux_par_jour_semaine_mois(self):
        s = self.a()["par"]["Nabeul"]
        self.assertEqual((s.total, s.jours, s.derniere), (22, 4, D(2026, 12, 7)))
        self.assertEqual(s.day[D(2026, 12, 1)], 5)
        self.assertEqual(s.week[D(2026, 11, 30)], 18)     # lundi 30/11 : 30/11 + 01/12 + 06/12 (dimanche)
        self.assertEqual(s.week[D(2026, 12, 7)], 4)       # semaine suivante
        self.assertEqual((s.month[D(2026, 11, 1)], s.month[D(2026, 12, 1)]), (10, 12))
        self.assertEqual(round(s.moyenne, 2), 5.5)

    def test_ensemble_et_delegation_sans_saisie(self):
        a = self.a()
        self.assertEqual(a["tout"].total, 29)
        self.assertEqual(a["par"]["Vide"].total, 0)
        self.assertEqual(a["noms"], ["Nabeul", "Korba", "Vide"])
        self.assertEqual(a["prevus"]["Vide"], 0)

    def test_delegation_inconnue_du_referentiel_conservee(self):
        a = report.analyse([(D(2026, 12, 1), "Ancienne", 4)], ["Nabeul"], {}, today=D(2026, 12, 8))
        self.assertEqual(a["noms"], ["Nabeul", "Ancienne"])
        self.assertEqual(a["par"]["Ancienne"].total, 4)

    def test_periode_du_au(self):
        a = self.a(du=D(2026, 12, 1), au=D(2026, 12, 6))
        self.assertEqual(a["tout"].total, 15)
        self.assertEqual((a["start"], a["end"]), (D(2026, 12, 1), D(2026, 12, 6)))
        self.assertEqual(len(a["days"]), 6)

    def test_fenetres(self):
        a = self.a()
        self.assertEqual((a["days"][0], a["days"][-1]), (D(2026, 11, 30), D(2026, 12, 8)))   # commence à la 1re saisie, finit aujourd'hui
        self.assertEqual(a["weeks"], [D(2026, 11, 30), D(2026, 12, 7)])
        self.assertEqual(a["months"], [D(2026, 11, 1), D(2026, 12, 1)])
        long = report.analyse([(D(2025, 1, 1), "Nabeul", 1)], ["Nabeul"], {}, today=D(2026, 12, 8))
        self.assertEqual((len(long["days"]), len(long["weeks"]), len(long["months"])), (report.DAYS_CHART, report.WEEKS, report.MONTHS))
        self.assertEqual(long["months"][-1], D(2026, 12, 1))

    def test_moyenne_mobile_et_avancement(self):
        s = self.a()["par"]["Nabeul"]
        self.assertEqual(report.moyenne_mobile(s, [D(2026, 12, 1)]), [round(15 / 7, 2)])
        self.assertEqual(report.avancement(50, 100), 50.0)
        self.assertEqual(report.avancement(250, 100), 100.0)   # plafonné comme le tableau de bord
        self.assertEqual(report.avancement(5, 0), 0.0)

    def test_pdf_sans_aucune_saisie_ni_delegation(self):
        a = report.analyse([], [], {}, today=D(2026, 12, 8))
        self.assertTrue(report.build(a, "Administrateur", dt.datetime(2026, 12, 8, 10, 0)).startswith(b"%PDF"))


class RapportRoutesTests(Base):
    def setUp(self):
        super().setUp()
        for d, n in ((1, 12), (2, 8), (9, 20)):
            self.db.suivi.insert_one({"date_jour": dt.datetime(2026, 11, d), "Delegation": "Nabeul", "ZDA": 101, "Interviewer": "Enq1", "nbre_Entretien": n})
        self.sup = self.app.test_client()
        self.assertEqual(self.login(self.sup, "S01", "passe-ali-123").status_code, 200)

    def test_non_connecte(self):
        self.assertEqual(self.app.test_client().get("/api/report/pdf").status_code, 401)

    def test_administrateur_telecharge(self):
        self.login()
        r = self.c.get("/api/report/pdf")
        self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"))
        self.assertTrue(r.data.startswith(b"%PDF"))
        self.assertIn("rapport_avancement_", r.headers["Content-Disposition"])
        self.assertEqual(r.headers["Cache-Control"], "no-store")

    def test_superviseur_refuse(self):
        r = self.sup.get("/api/report/pdf")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(r.data.startswith(b"%PDF"))

    def test_periode_et_validation(self):
        self.login()
        self.assertEqual(self.c.get("/api/report/pdf?du=2026-11-01&au=2026-11-05").status_code, 200)
        for q in ("du=pas-une-date", "au=2026-13-40", "du=2026-12-01&au=2026-11-01", "du=2000-01-01&au=2026-12-01"):
            self.assertEqual(self.c.get("/api/report/pdf?" + q).status_code, 400, q)

    def test_bouton_reserve_a_l_administrateur_dans_l_interface(self):
        html = self.app.test_client().get("/").get_data(as_text=True)
        i = html.index('id="frep"')
        self.assertIn("adm", html[html.rfind("<button", 0, i):i])   # masqué (classe .adm) pour tout autre rôle


class RapportObservateurTests(ObservateurBase):
    def test_observateur_refuse(self):
        self.assertEqual(self.obs.get("/api/report/pdf").status_code, 403)


if __name__ == "__main__":
    unittest.main()
