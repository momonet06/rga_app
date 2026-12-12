"""Configure la double authentification (TOTP) de l'administrateur.

    python scripts/totp_setup.py                  génère un secret, l'affiche, vérifie un premier code
    python scripts/totp_setup.py --secret XXXX    vérifie un secret existant (ex. après un changement de téléphone)

Le secret n'est écrit nulle part : le copier dans la variable d'environnement ADMIN_TOTP_SECRET de l'hébergeur.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rga import totp  # noqa: E402


def main(argv=None, ask=input, now=time.time, out=print):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--secret", help="secret existant à vérifier (au lieu d'en générer un)")
    ap.add_argument("--account", default="admin", help="nom affiché dans l'application d'authentification")
    ap.add_argument("--issuer", default="RGA Nabeul")
    ap.add_argument("--no-check", action="store_true", help="ne pas demander de code de vérification")
    a = ap.parse_args(argv)
    try:
        secret = a.secret or totp.new_secret()
        key = totp.normalize(secret)
    except ValueError as e:
        out(f"Secret invalide : {e}")
        return 2
    spaced = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
    out("Dans l'application d'authentification (Google Authenticator, Microsoft Authenticator, Aegis, FreeOTP…) :")
    out("  Ajouter un compte > saisir une clé de configuration, type « basé sur l'heure ».")
    out(f"  Clé : {spaced}")
    out(f"  Ou adresse otpauth (QR code) : {totp.uri(secret, a.account, a.issuer)}")
    try:   # QR code dans le terminal si la bibliothèque optionnelle `qrcode` est installée
        import qrcode
        qr = qrcode.QRCode()
        qr.add_data(totp.uri(secret, a.account, a.issuer))
        qr.print_ascii(invert=True)
    except ImportError:
        pass
    if not a.no_check:
        for _ in range(3):
            code = ask("Code à 6 chiffres affiché par l'application : ")
            if totp.verify(key, code, now()) is not None:
                out("Code correct : l'application est bien configurée.")
                break
            out("Code incorrect (vérifier l'heure du téléphone) — nouvel essai.")
        else:
            out("Trois codes incorrects : rien n'est validé. Recommencer avant de définir la variable.")
            return 1
    out("\nDéfinir sur l'hébergeur (Render : Environment) puis redéployer :")
    out(f"  ADMIN_TOTP_SECRET={secret}")
    out("Conserver ce secret dans un gestionnaire de mots de passe : il permet de reconfigurer un nouveau téléphone.")
    out("En cas de téléphone perdu : retirer la variable ADMIN_TOTP_SECRET, redéployer, puis refaire cette procédure.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
