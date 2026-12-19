"""Comportement côté navigateur (tri des colonnes, connexion 2FA) : exécute tests/js/*.test.js (jsdom). Ignoré si Node.js ou jsdom sont absents
(en local : `npm install --no-save jsdom` à la racine ; la CI l'installe)."""
import os
import shutil
import subprocess
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _node_et_jsdom():
    node = shutil.which("node")
    if not node:
        return None
    ok = subprocess.run([node, "-e", "require.resolve('jsdom')"], cwd=RACINE, capture_output=True).returncode == 0
    return node if ok else None


class TriDesColonnes(unittest.TestCase):
    def test_tri_dans_un_vrai_dom(self):
        node = _node_et_jsdom()
        if not node:
            self.skipTest("Node.js + jsdom non disponibles")
        r = subprocess.run([node, os.path.join("tests", "js", "sort.test.js")], cwd=RACINE, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("0 échec", r.stdout)

    def test_parcours_de_connexion_avec_2fa(self):
        node = _node_et_jsdom()
        if not node:
            self.skipTest("Node.js + jsdom non disponibles")
        r = subprocess.run([node, os.path.join("tests", "js", "login.test.js")], cwd=RACINE, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("0 échec", r.stdout)

    def test_bouton_afficher_masquer_le_mot_de_passe(self):
        node = _node_et_jsdom()
        if not node:
            self.skipTest("Node.js + jsdom non disponibles")
        r = subprocess.run([node, os.path.join("tests", "js", "pwtoggle.test.js")], cwd=RACINE, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("0 échec", r.stdout)

    def test_gabarit_du_champ_mot_de_passe(self):
        html = open(os.path.join(RACINE, "rga", "templates", "index.html"), encoding="utf-8").read()
        self.assertRegex(html, r'<button type="button" id="pwv" class="pwv" aria-label="Afficher le mot de passe" aria-pressed="false" aria-controls="pw">')
        css = open(os.path.join(RACINE, "static", "css", "app.css"), encoding="utf-8").read()
        self.assertIn(".pwv[aria-pressed=true] .off{display:block}", css)

    def test_vue_journal_des_saisies(self):
        node = _node_et_jsdom()
        if not node:
            self.skipTest("Node.js + jsdom non disponibles")
        r = subprocess.run([node, os.path.join("tests", "js", "journal.test.js")], cwd=RACINE, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("0 échec", r.stdout)

    def test_journal_est_reserve_a_l_administrateur_dans_la_page(self):
        html = open(os.path.join(RACINE, "rga", "templates", "index.html"), encoding="utf-8").read()
        self.assertRegex(html, r'<button data-v="journal" class="adm">')   # classe « adm » : visible seulement pour l'administrateur
        self.assertIn('<section id="v-journal"', html)
        self.assertIn('/static/js/journal.js?v={{V}}', html)
        self.assertLess(html.index("tables.js"), html.index("journal.js"))   # journal.js utilise COLS de tables.js

    def test_page_charge_sort_js_avant_les_ecrans(self):
        html = open(os.path.join(RACINE, "rga", "templates", "index.html"), encoding="utf-8").read()
        self.assertIn('/static/js/sort.js?v={{V}}', html)
        self.assertLess(html.index("core.js"), html.index("sort.js"))
        self.assertLess(html.index("sort.js"), html.index("tables.js"))

    def test_mises_a_jour_optimistes_de_l_interface(self):
        node = _node_et_jsdom()
        if not node:
            self.skipTest("Node.js + jsdom non disponibles")
        r = subprocess.run([node, os.path.join("tests", "js", "optimistic.test.js")], cwd=RACINE, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("0 échec", r.stdout)

    def test_page_charge_optimistic_js_avant_live_js(self):
        html = open(os.path.join(RACINE, "rga", "templates", "index.html"), encoding="utf-8").read()
        self.assertIn('/static/js/optimistic.js?v={{V}}', html)
        self.assertLess(html.index("core.js"), html.index("optimistic.js"))
        self.assertLess(html.index("optimistic.js"), html.index("live.js"))   # live.js appelle Opt (écritures en cours)
        css = open(os.path.join(RACINE, "static", "css", "app.css"), encoding="utf-8").read()
        self.assertIn(".tw tr.pend td", css)   # style des lignes en cours d'enregistrement

