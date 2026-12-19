"""Garde-fous sur TOUTES les routes : droits par rôle et robustesse face à des entrées hostiles.

Chaque route doit être classée ci-dessous. Une route ajoutée plus tard et non classée fait échouer ce fichier : on ne peut pas oublier de la protéger.
"""
import json
import os
import re

from tests.test_app import JSON, Base

# (méthode, règle Flask)
PUBLIC = {("GET", "/"), ("GET", "/index.html"), ("GET", "/favicon.ico"), ("GET", "/healthz"), ("GET", "/robots.txt"), ("GET", "/sitemap.xml"),
          ("GET", "/api/session"), ("POST", "/api/login"), ("POST", "/api/logout")}
TOUS_ROLES_CONNECTES = {("GET", "/api/carto"), ("GET", "/api/changes"), ("GET", "/api/data"), ("POST", "/api/ping"),
                        ("POST", "/api/profile/password"), ("GET", "/api/manual/<role>")}
SUPERVISEUR_ET_ADMIN = {("POST", "/api/<name>"), ("PUT", "/api/<name>/<rid>"), ("DELETE", "/api/<name>/<rid>"), ("POST", "/api/suivi/multi"),
                        ("GET", "/api/notes"), ("PUT", "/api/notes"), ("DELETE", "/api/notes"), ("GET", "/api/notes/history"), ("GET", "/api/notes/pdf")}
ADMIN_SEUL = {("POST", "/api/affectation/multi"), ("GET", "/api/audit"), ("POST", "/api/drivers"), ("PUT", "/api/drivers/<code>"),
              ("DELETE", "/api/drivers/<code>"), ("GET", "/api/export"), ("GET", "/api/observers"), ("POST", "/api/observers"),
              ("DELETE", "/api/observers/<code>"), ("GET", "/api/presence"), ("GET", "/api/report/pdf"), ("GET", "/api/users"),
              ("DELETE", "/api/users/<code>"), ("POST", "/api/users/<code>/password")}


def url(regle, valeurs):
    """Remplace <convertisseur:nom> / <nom> par la valeur du NOM du paramètre."""
    return re.sub(r"<(?:[^:>]+:)?([^>]+)>", lambda m: valeurs.get(m.group(1), "x"), regle)


class Acces(Base):
    def setUp(self):
        super().setUp()
        self.adm = self.app.test_client()
        self.login(self.adm)
        self.sup = self.app.test_client()
        self.login(self.sup, "S01", "passe-ali-123")
        o = self.adm.post("/api/observers", json={"nom": "Obs"}).get_json()
        self.obs = self.app.test_client()
        self.obs.post("/api/login", json={"login": o["code"], "password": o["password"]})
        self.obs.post("/api/profile/password", json={"current": o["password"], "new": "nouveau-mdp-123"})
        self.anon = self.app.test_client()
        self.val = {"name": "suivi", "rid": "000000000000000000000009", "oid": "000000000000000000000009", "code": "S09", "role": "admin"}

    def routes(self):
        for rule in sorted(self.app.url_map.iter_rules(), key=lambda r: r.rule):
            if rule.endpoint == "static":
                continue
            for m in sorted(rule.methods & {"GET", "POST", "PUT", "DELETE"}):
                yield m, rule.rule

    def appel(self, client, m, regle):
        return client.open(url(regle, self.val), method=m, json={} if m != "GET" else None, headers=JSON)

    def test_toute_route_est_classee(self):
        connues = PUBLIC | TOUS_ROLES_CONNECTES | SUPERVISEUR_ET_ADMIN | ADMIN_SEUL
        inconnues = [r for r in self.routes() if r not in connues]
        self.assertEqual(inconnues, [], "Route non classée : décidez qui peut l'appeler et ajoutez-la à la bonne liste de tests/test_acces.py")
        disparues = [r for r in connues if r not in set(self.routes())]
        self.assertEqual(disparues, [], "Route classée mais absente : retirez-la de la liste")

    def test_anonyme_refuse_partout_sauf_routes_publiques(self):
        for m, regle in self.routes():
            if (m, regle) in PUBLIC:
                continue
            self.assertEqual(self.appel(self.anon, m, regle).status_code, 401, f"{m} {regle} accessible sans connexion")

    def test_observateur_lecture_seule(self):
        autorises = TOUS_ROLES_CONNECTES | PUBLIC
        for m, regle in self.routes():
            if (m, regle) in autorises:
                continue
            self.assertEqual(self.appel(self.obs, m, regle).status_code, 403, f"{m} {regle} permis à un observateur")

    def test_superviseur_refuse_sur_les_routes_administrateur(self):
        for m, regle in ADMIN_SEUL:
            self.assertEqual(self.appel(self.sup, m, regle).status_code, 403, f"{m} {regle} permis à un superviseur")

    def test_manuels_par_role(self):
        self.assertEqual(self.sup.get("/api/manual/admin").status_code, 403)
        self.assertEqual(self.sup.get("/api/manual/superviseur").status_code, 200)
        self.assertEqual(self.obs.get("/api/manual/admin").status_code, 403)
        self.assertEqual(self.adm.get("/api/manual/admin").status_code, 200)
        self.assertEqual(self.adm.get("/api/manual/inconnu").status_code, 404)

    def test_superviseur_ne_sort_pas_de_son_perimetre(self):
        """Écritures de suivi sur la ZDA d'un autre superviseur (102 = Sami) ou sur une affectation : refusées."""
        ligne = {"date_jour": "2026-11-05", "Delegation": "Nabeul", "ZDA": 102, "Interviewer": "Enq2", "nbre_Entretien": 3}
        self.assertEqual(self.sup.post("/api/suivi", json=ligne).status_code, 400)
        self.assertEqual(self.sup.post("/api/affectation", json={"Jour": "2026-11-05", "Delegation": "Nabeul", "Secteur": "S1", "ZDA": 101, "Supervisor": "Ali"}).status_code, 403)


# Par défaut un échantillon représentatif (~6 s) ; RGA_FUZZ_FULL=1 lance la batterie complète (~30 s, plus de 80 000 requêtes).
COMPLET = os.environ.get("RGA_FUZZ_FULL") == "1"
CHAMPS = ["date_jour", "Jour", "Delegation", "Secteur", "ZDA", "Supervisor", "Interviewer", "nbre_Entretien", "lignes", "zda", "nom", "login",
          "password", "current", "new", "totp", "mois", "role", "cle", "texte", "categorie", "email", "gsm", "limit", "before"]
VALEURS = [None, True, 0, -1, 1.5, 10 ** 30, "", "x" * 3000, "'; DROP--", '{"$ne":1}', "<script>alert(1)</script>", "=1+1", "\x00", "é\u202e\U0001F600",
           [], [1, 2], {}, {"$gt": ""}, {"a": {"b": [1, {"c": None}]}}, "2026-13-45", "9999-12-31", "0001-01-01", "../../etc/passwd"]


class Robustesse(Acces):
    """Entrées hostiles sur toutes les routes d'écriture, en administrateur et en superviseur : jamais d'erreur 500 ni de trace dans la réponse."""

    def charges(self):
        yield b"{pas du json"
        yield b""
        yield b"[1,2,3]"
        yield b"null"
        yield ("[" * 3000 + "]" * 3000).encode()
        yield json.dumps({"a": "A" * 70000}).encode()
        for champ in (CHAMPS if COMPLET else ("ZDA", "date_jour", "Interviewer", "nbre_Entretien", "nom", "lignes", "zda", "password")):
            for v in VALEURS:
                yield json.dumps({champ: v}).encode()
        for v in VALEURS:
            yield json.dumps({c: v for c in CHAMPS}).encode()

    def verifie(self, client, m, regle, qui):
        u = url(regle, dict(self.val, code="S02"))
        for corps in self.charges():
            r = client.open(u, method=m, data=corps, headers=JSON)
            txt = r.get_data(as_text=True)[:2000]
            self.assertLess(r.status_code, 500, f"{qui} {m} {regle} <- {corps[:60]!r} : HTTP {r.status_code}")
            self.assertNotIn("Traceback", txt, f"{qui} {m} {regle} : trace dans la réponse")

    def test_routes_d_ecriture(self):
        ecritures = [(m, r) for m, r in self.routes() if m in ("POST", "PUT", "DELETE") and r not in PUBLIC]
        self.assertGreaterEqual(len(ecritures), 15)
        for m, regle in ecritures:
            for client, qui in ((self.adm, "admin"), (self.sup, "superviseur")):
                self.verifie(client, m, regle, qui)

    def test_routes_de_lecture_avec_parametres_hostiles(self):
        for m, regle in self.routes():
            if m != "GET" or (m, regle) in PUBLIC:
                continue
            for client, qui in ((self.adm, "admin"), (self.sup, "superviseur"), (self.obs, "observateur")):
                champs = ("du", "au", "mois", "role", "cle", "sheet", "action", "actor", "ref", "limit", "before") if COMPLET else ("du", "mois", "sheet", "limit", "before")
                valeurs = ("", "abc", "-1", "99999999999999999999", "1e999", "2026-13-45", "9999-12-31", "'; DROP", '{"$ne":1}', "[$ne]", "\x00", "é\U0001F600", "x" * 3000, "%zz")
                for champ in champs:
                    for v in (valeurs if COMPLET else valeurs[::2]):
                        r = client.get(url(regle, self.val) + f"?{champ}={v}")
                        self.assertLess(r.status_code, 500, f"{qui} GET {regle}?{champ}={v[:30]!r} : HTTP {r.status_code}")
                        self.assertNotIn(b"Traceback", r.get_data()[:2000])
