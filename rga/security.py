"""Sécurité transversale : HTTPS, CSRF, expiration de session, en-têtes, compression."""
import gzip
from urllib.parse import urlparse

from flask import g, jsonify, redirect, request, session

from . import clock
from .auth import session_revoked

UNSAFE = {"POST", "PUT", "DELETE", "PATCH"}
NO_REFRESH = {"/api/session", "/api/presence", "/api/changes"}   # lecture seule : ne prolonge pas la session
NO_REDIRECT = {"/healthz"}

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: https://tile.openstreetmap.org; connect-src 'self'; object-src 'none'; base-uri 'self'; "
       "form-action 'self'; frame-ancestors 'none'")

COMPRESSIBLE = ("text/", "application/json", "application/javascript", "application/xml",
                "application/manifest+json", "image/svg+xml")
_gz_cache = {}   # (chemin, etag) -> octets compressés (fichiers statiques)


def init_security(app, s):
    app.config.update(
        SESSION_COOKIE_SECURE=s.production,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Le préfixe __Host- impose Secure + Path=/ + aucun Domain (uniquement en HTTPS, donc en production).
        SESSION_COOKIE_NAME="__Host-rga" if s.production else "rga",
        PERMANENT_SESSION_LIFETIME=s.idle_seconds + 30,   # le cookie lui-même expire aussi (marge de 30 s)
        SESSION_REFRESH_EACH_REQUEST=False,               # seul le code ci-dessous prolonge la session
        MAX_CONTENT_LENGTH=64 * 1024,                     # corps de requête limité à 64 Ko
    )

    @app.before_request
    def force_https():
        if s.production and request.path not in NO_REDIRECT and request.headers.get("X-Forwarded-Proto") == "http":
            return redirect(request.url.replace("http://", "https://", 1), 301)

    @app.before_request
    def csrf_guard():
        """Défense CSRF en profondeur (en plus de SameSite=Lax) pour les écritures."""
        if request.method not in UNSAFE:
            return None
        o = request.headers.get("Origin")
        if (o and urlparse(o).netloc != request.host) or request.headers.get("Sec-Fetch-Site") == "cross-site":
            return _forbidden()
        # Un formulaire HTML d'un autre site ne peut pas envoyer du JSON sans pré-vérification CORS.
        if request.path.startswith("/api/") and request.mimetype != "application/json":
            return _forbidden("Content-Type application/json requis")
        return None

    @app.before_request
    def enforce_idle():
        """Expire la session après `idle_seconds` sans requête (5 min par défaut) ou après la durée absolue."""
        if not session.get("ok"):
            return
        if session_revoked():
            session.clear()
            return
        now = clock.now()
        if now - session.get("last", 0) > s.idle_seconds or now - session.get("t0", 0) > s.max_session_seconds:
            session.clear()
            g.expired = True
            return
        if request.path.startswith("/api/") and request.path not in NO_REFRESH:
            session["last"] = now

    @app.after_request
    def security_headers(r):
        p = request.path
        if p.startswith("/static/"):
            # URL versionnée (?v=hash) : cache d'un an ; sinon un jour.
            r.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if request.args.get("v")
                                          else "public, max-age=86400")
        elif p in ("/", "/robots.txt", "/sitemap.xml"):
            r.headers["Cache-Control"] = "no-cache"   # revalidation (ETag) : rapide et toujours à jour
        else:
            r.headers["Cache-Control"] = "no-store"
        r.headers.setdefault("Content-Security-Policy", CSP)
        r.headers.setdefault("X-Content-Type-Options", "nosniff")
        r.headers.setdefault("X-Frame-Options", "DENY")
        r.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        r.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        r.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        r.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if s.production:
            r.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if p.startswith("/api/") or p == "/healthz":
            r.headers["X-Robots-Tag"] = "noindex, nofollow"   # jamais d'index sur l'API
        return r

    @app.after_request
    def compress(r):
        """Compression gzip des réponses texte (HTML, JSON, JS, CSS) : pages plus légères, meilleur LCP."""
        if not r.mimetype.startswith(COMPRESSIBLE):
            return r
        r.vary.add("Accept-Encoding")
        if (r.status_code != 200 or r.headers.get("Content-Encoding")
                or "gzip" not in request.headers.get("Accept-Encoding", "")):
            return r
        etag, _ = r.get_etag()
        key = (request.path, etag) if etag else None
        data = _gz_cache.get(key) if key else None
        original = r.response
        if data is None:
            r.direct_passthrough = False
            raw = r.get_data()
            if len(raw) < 1024:
                return r
            data = gzip.compress(raw, 6, mtime=0)
            if key and len(_gz_cache) < 64:
                _gz_cache[key] = data
        r.direct_passthrough = False
        r.set_data(data)
        if hasattr(original, "close"):
            original.close()   # ferme le fichier statique ouvert par send_from_directory
        r.headers["Content-Encoding"] = "gzip"
        if etag:
            r.set_etag(etag, weak=True)
        return r


def _forbidden(msg="Accès refusé"):
    return jsonify(error=msg), 403
