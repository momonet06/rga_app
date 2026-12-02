"""Page d'accueil : le gabarit HTML est rendu une seule fois au démarrage (URL publique + version des assets)."""
import datetime as dt
import hashlib
import os

from .config import BASE

TEMPLATE = os.path.join(BASE, "rga", "templates", "index.html")
ASSET_DIRS = [os.path.join(BASE, "static", "css"), os.path.join(BASE, "static", "js")]
ASSET_FILES = [os.path.join(BASE, "static", "assets", "chart.umd.min.js"),
               os.path.join(BASE, "static", "assets", "motion.min.js"),
               os.path.join(BASE, "static", "assets", "leaflet", "leaflet.js"),
               os.path.join(BASE, "static", "assets", "leaflet", "leaflet.css"),
               os.path.join(BASE, "static", "assets", "logo.png")]


def _asset_paths():
    paths = list(ASSET_FILES)
    for d in ASSET_DIRS:
        if os.path.isdir(d):
            paths += [os.path.join(d, f) for f in sorted(os.listdir(d))]
    return [p for p in paths if os.path.isfile(p)]


def asset_version():
    """Empreinte du contenu des CSS/JS/images : change à chaque modification => cache navigateur d'un an sans risque."""
    h = hashlib.sha1()
    for p in _asset_paths():
        with open(p, "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()[:10]


def last_modified():
    paths = _asset_paths() + [TEMPLATE]
    return dt.date.fromtimestamp(max(os.path.getmtime(p) for p in paths))


def idle_text(seconds):
    return f"{seconds} secondes" if seconds % 60 else f"{seconds // 60} minute{'s' if seconds > 60 else ''}"


def build_shell(public_url, idle_seconds=300):
    with open(TEMPLATE, encoding="utf-8") as fh:
        html = fh.read()
    html = html.replace("{{PUBLIC_URL}}", public_url).replace("{{V}}", asset_version())
    html = html.replace("{{IDLE}}", idle_text(idle_seconds))
    etag = hashlib.sha1(html.encode("utf-8")).hexdigest()[:16]
    return html, etag, last_modified()
