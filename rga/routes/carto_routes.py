"""Cartographie : géométries des ZDA (champ `geographie` de la collection `zda`), au format GeoJSON.

Seules les géométries sortent ici. Les chiffres (entretiens approuvés, prévu, avancement) sont calculés côté navigateur
à partir de /api/data, qui est rafraîchi en temps réel : la carte reste donc toujours alignée sur le tableau de bord.
"""
import json

from flask import Blueprint, jsonify, session

from ..auth import auth
from ..ctx import db

bp = Blueprint("carto", __name__)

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
    """FeatureCollection des ZDA ayant une géographie ; `properties.code` sert de jointure avec les données de suivi."""
    query = None
    if session.get("role") == "superviseur":   # même périmètre que /api/data : seulement les ZDA affectées au superviseur
        mes = {a["ZDA"] for a in db.affectation.find({"Supervisor": session["name"]})}
        query = {"code": {"$in": list(mes)}}
    feats = []
    for z in db.zda.find(query or {}):
        geom = geometry_of(z.get("geographie"))
        if geom:
            feats.append({"type": "Feature", "properties": {"code": z.get("code")}, "geometry": geom})
    return jsonify(type="FeatureCollection", features=feats)
