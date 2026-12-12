"""TOTP (RFC 6238) avec la seule bibliothèque standard : SHA-1, 6 chiffres, pas de 30 s.

Compatible avec Google Authenticator, Microsoft Authenticator, Aegis, FreeOTP, 1Password, etc.
"""
import base64
import hashlib
import hmac
import re
import secrets
import struct
import urllib.parse

STEP = 30      # secondes par code
DIGITS = 6
DRIFT = 1      # pas tolérés de chaque côté (horloge du téléphone un peu décalée) : fenêtre de 90 s au total
MIN_BYTES = 10  # 80 bits minimum (RFC 4226) ; new_secret() en génère 160


def new_secret():
    """Secret aléatoire de 160 bits, en base32 (32 caractères) : ce qu'on saisit dans l'application d'authentification."""
    return base64.b32encode(secrets.token_bytes(20)).decode()


def normalize(secret):
    """Base32 → octets. Tolère espaces, tirets et minuscules (saisie manuelle). ValueError si invalide ou trop court."""
    s = re.sub(r"[\s-]", "", str(secret)).upper()
    key = base64.b32decode(s + "=" * (-len(s) % 8))   # binascii.Error (sous-classe de ValueError) si caractère invalide
    if len(key) < MIN_BYTES:
        raise ValueError("secret trop court (80 bits minimum)")
    return key


def code_at(key, step):
    mac = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    o = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** DIGITS:0{DIGITS}d}"


def verify(key, code, now, last_step=0):
    """Pas de temps du code s'il est valide et PLUS RÉCENT que `last_step`, sinon None.

    `last_step` (dernier pas accepté) interdit de rejouer un code déjà utilisé, même dans sa fenêtre de validité.
    """
    code = re.sub(r"\s", "", str(code))
    if not re.fullmatch(r"\d{%d}" % DIGITS, code):
        return None
    cur, found = int(now // STEP), None
    for s in range(cur - DRIFT, cur + DRIFT + 1):
        if hmac.compare_digest(code_at(key, s), code) and s > last_step:   # pas de sortie anticipée : temps constant
            found = s
    return found


def uri(secret, account, issuer):
    """Adresse otpauth:// (à transformer en QR code ou à saisir à la main dans l'application)."""
    label = urllib.parse.quote(f"{issuer}:{account}")
    q = urllib.parse.urlencode({"secret": secret, "issuer": issuer, "algorithm": "SHA1", "digits": DIGITS, "period": STEP})
    return f"otpauth://totp/{label}?{q}"
