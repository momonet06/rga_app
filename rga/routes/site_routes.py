"""Pages publiques : accueil, robots.txt, sitemap.xml, favicon, santé, redirections."""
from flask import Blueprint, Response, current_app, redirect, request, send_from_directory

from ..ctx import cfg

bp = Blueprint("site", __name__)


@bp.get("/")
def index():
    html, etag, _ = current_app.extensions["rga.shell"]
    r = Response(html, mimetype="text/html")
    r.set_etag(etag)
    return r.make_conditional(request)


@bp.get("/index.html")
def index_alias():
    return redirect("/", 301)   # une seule URL pour la page d'accueil (pas de contenu dupliqué)


@bp.get("/favicon.ico")
def favicon():
    return send_from_directory(current_app.static_folder, "favicon.ico", max_age=86400)


@bp.get("/healthz")
def healthz():
    """Sonde de santé pour Render (ne dépend pas de MongoDB : une panne de base ne doit pas redémarrer le service)."""
    return Response("ok", mimetype="text/plain")


@bp.get("/robots.txt")
def robots():
    txt = f"User-agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: {cfg.public_url}/sitemap.xml\n"
    return Response(txt, mimetype="text/plain")


@bp.get("/sitemap.xml")
def sitemap():
    _, _, lastmod = current_app.extensions["rga.shell"]
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           f'  <url><loc>{cfg.public_url}/</loc><lastmod>{lastmod.isoformat()}</lastmod></url>\n</urlset>\n')
    return Response(xml, mimetype="application/xml")
