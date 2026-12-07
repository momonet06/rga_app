"""Tests des manuels d'utilisation (PDF) : droits d'accès, contenu propre à chaque rôle, caractères imprimables, entrées du menu."""
import unittest

from rga import manual
from tests.test_app import JSON, Base  # noqa: F401  (JSON importé pour cohérence avec les autres fichiers de tests)


def textes(blocs):
    for b in blocs:
        for x in b[1:]:
            if isinstance(x, str):
                yield x
            elif isinstance(x, list):
                for y in x:
                    if isinstance(y, str):
                        yield y
                    elif isinstance(y, list):
                        yield from (z for z in y if isinstance(z, str))


class ContenuTests(unittest.TestCase):
    def test_chaque_manuel_a_son_contenu(self):
        adm = "\n".join(textes(manual.contenu("admin")))
        sup = "\n".join(textes(manual.contenu("superviseur")))
        for mot in ("Affectations (administrateur)", "Comptes (administrateur)", "APP_PASSWORD", "Gérer les chauffeurs", "Télécharger Excel"):
            self.assertIn(mot, adm, mot)
        for mot in ("Affectations (administrateur)", "Comptes (administrateur)", "APP_PASSWORD", "Gérer les chauffeurs"):
            self.assertNotIn(mot, sup, mot)                      # rien de réservé à l'administrateur dans le manuel du superviseur
        for mot in ("Changer mon mot de passe", "vos chauffeurs", "première connexion"):
            self.assertIn(mot, sup, mot)
        for t in (adm, sup):                                     # barèmes et règles de notation décrits dans les deux manuels
            for mot in ("× 120", "24", "catégorie", "Historique du mois", "Télécharger en PDF", "pas de catégorie"):
                self.assertIn(mot.lower(), t.lower(), mot)

    def test_caracteres_imprimables_en_pdf(self):
        for role in manual.ROLES:                                # polices PDF standard : ni émojis ni flèches (sinon « ? » dans le document)
            for t in textes(manual.contenu(role)):
                try:
                    t.encode("cp1252")
                except UnicodeEncodeError as e:
                    self.fail(f"{role} : caractère non imprimable {t[e.start]!r} dans « {t[:60]} »")

    def test_duree_de_session_lue_dans_la_configuration(self):
        self.assertIn("10 minutes", "\n".join(textes(manual.contenu("admin", idle_seconds=600))))
        self.assertIn("1 minute", "\n".join(textes(manual.contenu("superviseur", idle_seconds=60))))


class ManuelRoutesTests(Base):
    def setUp(self):
        super().setUp()
        self.sup = self.app.test_client()
        self.assertEqual(self.login(self.sup, "S01", "passe-ali-123").status_code, 200)

    def test_non_connecte(self):
        c = self.app.test_client()
        self.assertEqual(c.get("/api/manual/admin").status_code, 401)
        self.assertEqual(c.get("/api/manual/superviseur").status_code, 401)

    def test_administrateur_telecharge_les_deux(self):
        self.login()
        for role, nom in (("admin", "manuel_administrateur.pdf"), ("superviseur", "manuel_superviseur.pdf")):
            r = self.c.get(f"/api/manual/{role}")
            self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"), role)
            self.assertTrue(r.data.startswith(b"%PDF"))
            self.assertIn(nom, r.headers["Content-Disposition"])
            self.assertGreater(r.data.count(b"/Type /Page") - r.data.count(b"/Type /Pages"), 3)   # un vrai manuel de plusieurs pages

    def test_superviseur_ne_telecharge_que_le_sien(self):
        r = self.sup.get("/api/manual/superviseur")
        self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"))
        self.assertEqual(self.sup.get("/api/manual/admin").status_code, 403)

    def test_role_inconnu(self):
        self.login()
        self.assertEqual(self.c.get("/api/manual/chauffeur").status_code, 404)

    def test_entrees_du_menu_sous_profil(self):
        html = self.app.test_client().get("/").get_data(as_text=True)
        i, a, s, x = (html.index(m) for m in ('data-go="profil"', 'data-manual="admin"', 'data-manual="superviseur"', "Télécharger Excel"))
        self.assertTrue(i < a < s < x)                           # sous « Mon profil », avant l'export Excel
        self.assertIn('class="adm" data-manual="admin"', html)   # celui de l'administrateur est masqué aux superviseurs


if __name__ == "__main__":
    unittest.main()
