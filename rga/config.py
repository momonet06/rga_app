"""Configuration : variables d'environnement (prioritaires) + fichier .env optionnel."""
import datetime as dt
import os
import re

from . import totp

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _parse_value(raw):
    """Valeur d'une ligne .env : gère les guillemets et ignore les commentaires en fin de ligne (` # ...`)."""
    raw = raw.strip()
    if raw.startswith("#"):   # « CLE=   # commentaire » : valeur vide (piège classique du .env.example copié tel quel)
        return ""
    if raw and raw[0] in "\"'":
        end = raw.find(raw[0], 1)
        return raw[1:end] if end > 0 else raw[1:]
    m = re.search(r"\s#", raw)
    return (raw[:m.start()] if m else raw).strip()


def read_dotenv(path):
    values = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    values[k.strip()] = _parse_value(v)
    return values


def _date(value, default):
    """Date AAAA-MM-JJ ; valeur absente ou invalide : `default`."""
    try:
        return dt.date.fromisoformat(str(value).strip())
    except ValueError:
        return default


def _int(value, default, minimum=1):
    try:
        return max(minimum, int(value))
    except (TypeError, ValueError):
        return default


class Settings:
    """`env` : mapping à utiliser à la place de os.environ (tests). `dotenv=False` ignore le fichier .env."""

    def __init__(self, env=None, dotenv=True):
        values = read_dotenv(os.path.join(BASE, ".env")) if dotenv else {}
        values.update(os.environ if env is None else env)   # l'environnement l'emporte sur .env
        g = values.get
        # Sécurisé par défaut : on est en production sauf si DEV=1 est défini explicitement.
        # (Une détection par variable d'hébergeur échouait « en mode ouvert » sur les autres hébergeurs.)
        self.dev = str(g("DEV", "")).strip().lower() in ("1", "true", "yes", "on")
        self.production = not self.dev
        self.password = g("APP_PASSWORD", "")
        self.secret_key = g("SECRET_KEY", "")
        self.admin_login = g("ADMIN_LOGIN", "admin").strip().lower()
        self.admin_totp_secret = g("ADMIN_TOTP_SECRET", "").strip()   # double authentification de l'administrateur (voir README)
        self.mongo_uri = g("MONGO_URI", "")
        self.mongo_db = g("MONGO_DB", "rga")
        self.public_url = g("PUBLIC_URL", "https://rga-app.onrender.com").rstrip("/")
        # Sécurité de session
        self.idle_seconds = _int(g("SESSION_IDLE_SECONDS"), 300)            # 5 min d'inactivité
        self.max_session_seconds = _int(g("SESSION_MAX_SECONDS"), 8 * 3600)  # durée absolue maximale
        # Premier jour de campagne : une saisie de suivi ne peut pas être antérieure (ni postérieure à aujourd'hui, heure de Tunis)
        self.suivi_min_date = _date(g("SUIVI_MIN_DATE"), dt.date(2026, 1, 1))
        # Coordonnées du créateur affichées à l'administrateur (jamais dans le code public)
        self.owner_name = g("OWNER_NAME", "Jhinaoui Med")
        self.owner_phone = g("OWNER_PHONE", "")
        self.host = g("HOST") or ("0.0.0.0" if g("PORT") else "127.0.0.1")
        self.port = _int(g("PORT"), 5000)
        self._validate()

    def _validate(self):
        self.admin_totp_key = None
        if self.admin_totp_secret:   # vérifié aussi hors production : un secret invalide ne doit pas passer inaperçu
            try:
                self.admin_totp_key = totp.normalize(self.admin_totp_secret)
            except ValueError as e:
                raise RuntimeError(f"ADMIN_TOTP_SECRET invalide ({e}) : base32 attendu, genere par scripts/totp_setup.py")
        if self.production:   # refuse de démarrer en production avec une configuration faible (définir DEV=1 en local)
            if self.password in ("", "changeme") or len(self.password) < 12:
                raise RuntimeError("APP_PASSWORD doit etre defini (12 caracteres minimum) en production.")
            if len(self.secret_key) < 32:
                raise RuntimeError("SECRET_KEY doit etre defini (32 caracteres minimum) en production.")
            if not self.mongo_uri:
                raise RuntimeError("MONGO_URI doit etre defini en production.")
        if not self.mongo_uri:
            self.mongo_uri = "mongodb://localhost:27017"
