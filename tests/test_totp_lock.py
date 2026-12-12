"""Double authentification de l'administrateur (TOTP) et verrou de compte « appareil connu »."""
import time
import unittest
from unittest import mock

from rga import totp
from rga.config import Settings
from tests.test_app import ENV, Base

SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"   # 20 octets, base32
KEY = totp.normalize(SECRET)
PW = "motdepasse-admin-12"
ALI = ("S01", "passe-ali-123")


class TotpPur(unittest.TestCase):
    def test_vecteurs_rfc_6238(self):   # annexe B de la RFC, SHA-1, secret « 12345678901234567890 » (6 derniers chiffres)
        key = b"12345678901234567890"
        for t, attendu in ((59, "287082"), (1111111109, "081804"), (1111111111, "050471"),
                           (1234567890, "005924"), (2000000000, "279037"), (20000000000, "353130")):
            self.assertEqual(totp.code_at(key, t // 30), attendu, t)

    def test_secret_genere_et_saisie_tolerante(self):
        s = totp.new_secret()
        self.assertEqual((len(s), len(totp.normalize(s))), (32, 20))
        spaced = " ".join(SECRET[i:i + 4] for i in range(0, 32, 4)).lower()
        self.assertEqual(totp.normalize(spaced), KEY)
        for mauvais in ("", "ABC", "1111111111111111", "pas du base32 !!"):
            with self.assertRaises(ValueError):
                totp.normalize(mauvais)

    def test_fenetre_de_derive(self):
        now = 1_794_744_000.0
        step = int(now // 30)
        for decal, attendu in ((-2, None), (-1, step - 1), (0, step), (1, step + 1), (2, None)):
            self.assertEqual(totp.verify(KEY, totp.code_at(KEY, step + decal), now), attendu, decal)

    def test_rejeu_et_formats(self):
        now = 1_794_744_000.0
        step = int(now // 30)
        code = totp.code_at(KEY, step)
        self.assertEqual(totp.verify(KEY, code, now, last_step=step - 1), step)
        self.assertIsNone(totp.verify(KEY, code, now, last_step=step))        # déjà utilisé
        self.assertEqual(totp.verify(KEY, code[:3] + " " + code[3:], now), step)   # espace toléré
        for mauvais in ("", "12345", "1234567", "abcdef", None):
            self.assertIsNone(totp.verify(KEY, mauvais, now))

    def test_uri_otpauth(self):
        u = totp.uri(SECRET, "admin", "RGA Nabeul")
        self.assertTrue(u.startswith("otpauth://totp/RGA%20Nabeul%3Aadmin?"))
        self.assertIn("secret=" + SECRET, u)
        self.assertIn("digits=6", u)


class Configuration(unittest.TestCase):
    def test_secret_valide_ou_refuse_au_demarrage(self):
        self.assertEqual(Settings(dict(ENV, ADMIN_TOTP_SECRET=SECRET), False).admin_totp_key, KEY)
        self.assertIsNone(Settings(dict(ENV), False).admin_totp_key)
        with self.assertRaises(RuntimeError) as cm:
            Settings(dict(ENV, ADMIN_TOTP_SECRET="n'importe quoi"), False)
        self.assertIn("ADMIN_TOTP_SECRET", str(cm.exception))


class Admin2FA(Base):
    env = dict(ENV, ADMIN_TOTP_SECRET=SECRET)

    def code(self, decal=0):
        return totp.code_at(KEY, int(self.t // 30) + decal)

    def login2(self, c=None, pw=PW, code=None, ip="10.0.0.1"):
        d = {"login": "admin", "password": pw}
        if code is not None:
            d["totp"] = code
        return (c or self.c).post("/api/login", json=d, environ_overrides={"REMOTE_ADDR": ip})

    def test_sans_code_pas_de_session(self):
        r = self.login2()
        self.assertEqual((r.status_code, r.get_json()["totp_required"]), (401, True))
        self.assertFalse(self.c.get("/api/session").get_json()["ok"])
        self.assertEqual(self.c.get("/api/export").status_code, 401)

    def test_bon_code_ouvre_la_session_et_l_etat_est_expose(self):
        r = self.login2(code=self.code())
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.get_json()["role"], r.get_json()["totp"]), ("admin", True))
        self.assertEqual(self.c.get("/api/export").status_code, 200)

    def test_mauvais_mot_de_passe_ne_revele_rien(self):   # pas de « totp_required » : on ne confirme pas que le mot de passe est juste
        r = self.login2(pw="faux", code=self.code())
        self.assertEqual((r.status_code, r.get_json()), (401, {"error": "Identifiant ou mot de passe incorrect"}))
        r = self.login2(pw="faux")
        self.assertNotIn("totp_required", r.get_json())

    def test_mauvais_code_refuse_et_compte(self):
        for _ in range(5):
            r = self.login2(code="000000")
            self.assertEqual((r.status_code, r.get_json()["error"]), (401, "Code de vérification incorrect"))
        self.assertEqual(self.login2(code=self.code()).status_code, 429)   # couple (IP, admin) verrouillé après 5 échecs

    def test_demander_le_code_n_est_pas_un_echec(self):
        for _ in range(12):
            self.assertEqual(self.login2().status_code, 401)
        self.assertEqual(self.login2(code=self.code()).status_code, 200)

    def test_un_code_ne_sert_qu_une_fois(self):
        c = self.code()
        self.assertEqual(self.login2(code=c).status_code, 200)
        self.c.post("/api/logout", json={})
        self.assertEqual(self.login2(c=self.app.test_client(), code=c, ip="10.0.0.2").status_code, 401)   # rejeu refusé
        self.t += 30                                                                                    # code suivant : accepté
        self.assertEqual(self.login2(c=self.app.test_client(), code=self.code(), ip="10.0.0.3").status_code, 200)

    def test_derive_d_horloge_toleree_mais_pas_plus(self):
        self.assertEqual(self.login2(code=self.code(-1)).status_code, 200)
        self.assertEqual(self.login2(c=self.app.test_client(), code=self.code(-2), ip="10.0.0.2").status_code, 401)

    def test_codes_devines_par_un_attaquant_qui_connait_le_mot_de_passe(self):
        for i in range(10):   # 10 codes faux depuis 10 IP différentes : plus aucun essai, même avec le BON code
            self.login2(code="000000", ip="10.1.0.%d" % i)
        r = self.login2(code=self.code(), ip="10.1.1.1")
        self.assertEqual(r.status_code, 429)

    def test_les_autres_comptes_ne_sont_pas_concernes(self):
        r = self.login(self.app.test_client(), *ALI)
        self.assertEqual((r.status_code, r.get_json()["role"]), (200, "superviseur"))
        self.assertNotIn("totp", r.get_json())

    def test_journal(self):
        with self.assertLogs(self.app.logger, "INFO") as cm:
            self.login2()
            self.login2(code="000000")
            self.login2(code=self.code())
        s = "\n".join(cm.output)
        self.assertIn("login_2fa_requis", s)
        self.assertIn("cause=code_2fa", s)
        self.assertIn("2fa=oui", s)
        self.assertNotIn("000000", s)


class SansDoubleAuthentification(Base):
    def test_comportement_inchange(self):
        r = self.login()
        self.assertEqual((r.status_code, r.get_json()["totp"]), (200, False))


class VerrouDeCompte(Base):
    """Avant : 4 IP × 5 échecs bloquaient l'administrateur pour tout le monde, même avec le bon mot de passe."""

    def attaque(self, ident="admin", ips=4, par_ip=5, reseau=9):
        for i in range(ips):
            for _ in range(par_ip):
                self.app.test_client().post("/api/login", json={"login": ident, "password": "faux"},
                                            environ_overrides={"REMOTE_ADDR": "10.%d.%d.1" % (reseau, i)})

    def tenter(self, c, ident, pw, ip="10.7.7.7"):
        return c.post("/api/login", json={"login": ident, "password": pw}, environ_overrides={"REMOTE_ADDR": ip})

    def test_appareil_connu_n_est_pas_bloque_par_l_attaque(self):
        legitime = self.app.test_client()
        self.assertEqual(self.tenter(legitime, "admin", PW, "10.5.5.5").status_code, 200)   # reçoit le cookie
        legitime.post("/api/logout", json={})
        self.attaque()
        self.assertEqual(self.tenter(self.app.test_client(), "admin", PW).status_code, 429)  # inconnu : verrou intact
        self.assertEqual(self.tenter(legitime, "admin", PW).status_code, 200)                # appareil connu : passe

    def test_pareil_pour_un_superviseur(self):
        c = self.app.test_client()
        self.assertEqual(self.tenter(c, *ALI).status_code, 200)
        c.post("/api/logout", json={})
        self.attaque("S01")
        self.assertEqual(self.tenter(self.app.test_client(), *ALI).status_code, 429)
        self.assertEqual(self.tenter(c, *ALI).status_code, 200)

    def test_le_cookie_ne_remplace_pas_le_mot_de_passe(self):
        c = self.app.test_client()
        self.tenter(c, "admin", PW, "10.5.5.5")
        c.post("/api/logout", json={})
        r = self.tenter(c, "admin", "faux")
        self.assertEqual(r.status_code, 401)

    def test_cookie_d_un_autre_compte_inutile(self):
        c = self.app.test_client()
        self.tenter(c, *ALI)
        c.post("/api/logout", json={})
        self.attaque()   # admin verrouillé
        self.assertEqual(self.tenter(c, "admin", PW).status_code, 429)   # le cookie de S01 ne vaut rien pour « admin »

    def test_cookie_invalide_apres_changement_de_mot_de_passe(self):
        c = self.app.test_client()
        self.tenter(c, *ALI)
        c.post("/api/logout", json={})
        adm = self.app.test_client()
        self.login(adm)
        self.assertEqual(adm.post("/api/users/S01/password", json={"password": "nouveau-passe-456"}).status_code, 200)
        self.attaque("S01")
        self.assertEqual(self.tenter(c, "S01", "nouveau-passe-456").status_code, 429)   # ancien cookie lié à l'ancien mot de passe

    def test_cookie_falsifie_ou_expire(self):
        c = self.app.test_client()
        self.tenter(c, "admin", PW, "10.5.5.5")
        c.post("/api/logout", json={})
        valeur = c.get_cookie("rga_dev").value
        self.attaque()
        pirate = self.app.test_client()
        pirate.set_cookie("rga_dev", valeur[:-3] + ("AAA" if not valeur.endswith("AAA") else "BBB"))
        self.assertEqual(self.tenter(pirate, "admin", PW).status_code, 429)            # signature altérée : inconnu
        self.assertEqual(self.tenter(c, "admin", PW).status_code, 200)                 # contrôle : le vrai cookie passe
        c.post("/api/logout", json={})
        self.attaque(reseau=8)   # le succès ci-dessus a remis à zéro le compteur du compte : nouvelle attaque, depuis d'autres IP
        plus_tard = time.time() + 31 * 86400    # itsdangerous date le jeton avec l'heure réelle (pas clock.now)
        with mock.patch("itsdangerous.timed.time", mock.Mock(time=lambda: plus_tard)):
            self.assertEqual(self.tenter(c, "admin", PW).status_code, 429)             # au-delà de 30 jours : expiré

    def test_les_echecs_d_un_appareil_connu_ne_comptent_pas_dans_le_verrou_de_compte(self):
        c = self.app.test_client()
        self.tenter(c, "admin", PW, "10.5.5.5")
        for i in range(25):   # 25 fautes de frappe depuis 25 IP différentes
            self.tenter(c, "admin", "faux", "10.6.%d.1" % i)
        self.assertEqual(self.tenter(self.app.test_client(), "admin", PW, "10.8.8.8").status_code, 200)

    def test_les_limites_par_ip_restent_actives_pour_un_appareil_connu(self):
        c = self.app.test_client()
        self.tenter(c, "admin", PW, "10.5.5.5")
        for _ in range(5):
            self.tenter(c, "admin", "faux", "10.5.5.5")
        self.assertEqual(self.tenter(c, "admin", PW, "10.5.5.5").status_code, 429)

    def test_attaque_sans_cookie_inchangee(self):   # sans appareil connu, le verrou de compte protège toujours
        self.attaque()
        self.assertEqual(self.tenter(self.app.test_client(), "admin", PW).status_code, 429)
        self.assertEqual(self.tenter(self.app.test_client(), *ALI).status_code, 200)   # un autre compte n'est pas touché

    def test_cookie_http_only_samesite(self):
        c = self.app.test_client()
        r = self.tenter(c, "admin", PW)
        cookie = next(x for x in r.headers.getlist("Set-Cookie") if x.startswith("rga_dev="))
        for flag in ("HttpOnly", "SameSite=Lax", "Path=/", "Max-Age=%d" % (30 * 86400)):
            self.assertIn(flag, cookie)


if __name__ == "__main__":
    unittest.main()


class ScriptDeConfiguration(unittest.TestCase):
    def _lancer(self, argv, codes):
        import importlib.util
        import os
        spec = importlib.util.spec_from_file_location("totp_setup", os.path.join(os.path.dirname(__file__), "..", "scripts", "totp_setup.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        lignes, reponses = [], iter(codes)
        rc = m.main(argv, ask=lambda _: next(reponses), now=lambda: 1_794_744_000.0, out=lignes.append)
        return rc, "\n".join(lignes)

    def test_secret_existant_bon_code(self):
        bon = totp.code_at(KEY, int(1_794_744_000.0 // 30))
        rc, sortie = self._lancer(["--secret", SECRET], [bon])
        self.assertEqual(rc, 0)
        self.assertIn("ADMIN_TOTP_SECRET=" + SECRET, sortie)
        self.assertIn("otpauth://totp/", sortie)

    def test_trois_codes_faux_ne_valident_rien(self):
        rc, sortie = self._lancer(["--secret", SECRET], ["000000", "111111", "222222"])
        self.assertEqual(rc, 1)
        self.assertNotIn("ADMIN_TOTP_SECRET=", sortie)

    def test_secret_invalide(self):
        self.assertEqual(self._lancer(["--secret", "pas valide"], [])[0], 2)

    def test_generation_sans_verification(self):
        rc, sortie = self._lancer(["--no-check"], [])
        self.assertEqual(rc, 0)
        self.assertRegex(sortie, r"ADMIN_TOTP_SECRET=[A-Z2-7]{32}")
