"""Lecture du tableau de bord et CRUD des collections `suivi` et `affectation`."""
from bson import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, abort, jsonify, session
from pymongo import ASCENDING

import datetime as dt
from collections import Counter

from ..auth import auth, mine
from ..ctx import db
from ..http import body
from ..validation import SHEETS, check_suivi, clean, to_doc

bp = Blueprint("data", __name__)


def iso(v):
    return v.date().isoformat() if isinstance(v, dt.datetime) else v.isoformat() if isinstance(v, dt.date) else v


def read_rows(name, query=None):
    cols = SHEETS[name]["cols"]
    return [{"id": str(d["_id"]), **{c: iso(d.get(c)) for c in cols}}
            for d in db[name].find(query or {}).sort("_id", ASCENDING)]


def coll(name, keys, query=None):
    return [{k: d.get(k) for k in keys} for d in db[name].find(query or {}).sort("_id", ASCENDING)]


def read_ref():
    return dict(
        supervisors=coll("supervisors", ["code", "nom", "email", "gsm"]),
        interviewers=coll("interviewers", ["code_s", "code", "nom"]),
        sectors=coll("sectors", ["deleg", "code", "nom"]),
        delegations=coll("delegations", ["code", "nom"]),
        zda=coll("zda", ["sect", "code", "expl"]))


def to_oid(rid):
    try:
        return ObjectId(rid)
    except (InvalidId, TypeError):
        abort(404)


def guard(name, rid=None):
    """L'administrateur peut tout ; un superviseur ne touche qu'au `suivi` de ses propres ZDA."""
    if session.get("role") == "admin":
        return
    if name != "suivi":
        abort(403)
    if rid is not None:
        row = db.suivi.find_one({"_id": rid}, {"ZDA": 1})
        if not row or not db.affectation.count_documents({"Supervisor": session["name"], "ZDA": row["ZDA"]}, limit=1):
            abort(403)


@bp.get("/api/data")
@auth
def data():
    ref, aff, suivi = read_ref(), read_rows("affectation"), read_rows("suivi")
    if session.get("role") == "superviseur":      # le superviseur ne voit que son périmètre
        nom, code = session["name"], session["sup"]
        # Nombre total de ZDA par délégation, calculé AVANT le filtrage : le tableau de bord affiche « ZDA couvertes » sur le total
        # de la délégation, pas sur les seules ZDA du superviseur. Seuls des compteurs sortent d'ici, jamais les ZDA des autres.
        deleg_de = {x["code"]: x["deleg"] for x in ref["sectors"]}
        par_deleg = Counter(deleg_de.get(x["sect"]) for x in ref["zda"])
        aff = [x for x in aff if x["Supervisor"] == nom]
        z = {x["ZDA"] for x in aff}
        suivi = [x for x in suivi if x["ZDA"] in z]
        ref["zda"] = [x for x in ref["zda"] if x["code"] in z]
        sc = {x["sect"] for x in ref["zda"]}
        ref["sectors"] = [x for x in ref["sectors"] if x["code"] in sc]
        dl = {x["deleg"] for x in ref["sectors"]}
        ref["delegations"] = [x for x in ref["delegations"] if x["code"] in dl]
        ref["zda_par_deleg"] = {c: par_deleg[c] for c in dl}
        ref["supervisors"] = [x for x in ref["supervisors"] if x["code"] == code]
        ref["interviewers"] = [x for x in ref["interviewers"] if x["code_s"] == code]
    return jsonify(ref=ref, suivi=suivi, affectation=aff)


@bp.post("/api/<name>")
@auth
def add(name):
    if name not in SHEETS:
        return jsonify(error="Inconnu"), 404
    guard(name)
    vals = clean(name, body())
    if name == "suivi":
        check_suivi(vals, mine())
    res = db[name].insert_one(to_doc(name, vals))
    return jsonify(ok=True, id=str(res.inserted_id))


@bp.put("/api/<name>/<rid>")
@auth
def edit(name, rid):
    if name not in SHEETS:
        return jsonify(error="Inconnu"), 404
    oid = to_oid(rid)
    guard(name, oid)
    vals = clean(name, body())
    if name == "suivi":
        check_suivi(vals, mine())
    if not db[name].update_one({"_id": oid}, {"$set": to_doc(name, vals)}).matched_count:
        return jsonify(error="Inconnu"), 404
    return jsonify(ok=True)


@bp.delete("/api/<name>/<rid>")
@auth
def delete(name, rid):
    if name not in SHEETS:
        return jsonify(error="Inconnu"), 404
    oid = to_oid(rid)
    guard(name, oid)
    db[name].delete_one({"_id": oid})
    return jsonify(ok=True)
