"""Cartographie : géométries des ZDA (champ `geographie` de la collection `zda`), au format GeoJSON.

Seules les géométries sortent ici. Les chiffres (entretiens approuvés, prévu, avancement) sont calculés côté navigateur
à partir de /api/data, qui est rafraîchi en temps réel : la carte reste donc toujours alignée sur le tableau de bord.
"""
import hashlib
import json

from flask import Blueprint, current_app, session

from ..auth import auth
from ..ctx import db

bp = Blueprint("carto", __name__)

CARTO_TTL = 600   # secondes : une géométrie modifiée à la main dans MongoDB apparaît au plus tard après ce délai (ou au redémarrage)

GEOMETRIES = {"Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon"}


def geometry_of(g):
    """Extrait la géométrie GeoJSON du champ `geographie`.

    Accepte un Feature (cas prévu), une géométrie seule, un FeatureCollection d'un seul élément, ou le même objet stocké
    sous forme de texte JSON. Renvoie None si le contenu n'est pas exploitable (la ZDA est alors simplement absente de la carte).
    """
    if isinstance(g, str):
        try:
            g = json.loads(g)
        except ValueError:
            return None
    if not isinstance(g, dict):
        return None
    t = g.get("type")
    if t == "FeatureCollection":
        feats = g.get("features") or []
        return geometry_of(feats[0]) if len(feats) == 1 else None
    if t == "Feature":
        g = g.get("geometry")
        if not isinstance(g, dict):
            return None
        t = g.get("type")
    if t in GEOMETRIES and isinstance(g.get("coordinates"), list) and g["coordinates"]:
        return {"type": t, "coordinates": g["coordinates"]}
    return None


@bp.get("/api/carto")
@auth
def carto():
    """FeatureCollection des ZDA ayant une géographie ; `properties.code` sert de jointure avec les données de suivi.

    Les géométries pèsent lourd et changent rarement : la réponse (JSON déjà sérialisé) est gardée en mémoire `CARTO_TTL` secondes,
    par périmètre. La clé est le **jeu de ZDA** visibles (et non l'identité du superviseur) : une affectation modifiée change la clé,
    donc un superviseur ne voit jamais une carte périmée ni celle d'un autre périmètre. L'ETag (empreinte du contenu) permet aussi
    au cache gzip de `security.py` de ne compresser qu'une fois.
    """
    codes = None   # administrateur et observateur : toutes les ZDA
    if session.get("role") == "superviseur":   # même périmètre que /api/data : seulement les ZDA affectées au superviseur
        codes = frozenset(a["ZDA"] for a in db.affectation.find({"Supervisor": session["name"]}, {"ZDA": 1}))
    cache = current_app.extensions["rga.carto_cache"]
    hit = cache.get(codes)   # None = tout le monde ; frozenset = périmètre d'un superviseur
    if hit is None:
        query = {} if codes is None else {"code": {"$in": list(codes)}}
        feats = []
        for z in db.zda.find(query, {"code": 1, "geographie": 1}):
            geom = geometry_of(z.get("geographie"))
            if geom:
                feats.append({"type": "Feature", "properties": {"code": z.get("code")}, "geometry": geom})
        payload = current_app.json.dumps({"type": "FeatureCollection", "features": feats}).encode()
        hit = (payload, hashlib.sha1(payload).hexdigest()[:20])
        cache.put(codes, hit)
    r = current_app.response_class(hit[0], mimetype="application/json")
    r.set_etag(hit[1])
    return r
