"""Lecture du tableau de bord et CRUD des collections `suivi` et `affectation`."""
from bson import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, abort, current_app, jsonify, session
from pymongo import ASCENDING
from pymongo.errors import BulkWriteError, DuplicateKeyError

import datetime as dt
from collections import Counter

from .. import rev
from ..auth import auth, mine
from ..ctx import db
from ..exc import ValidationError
from ..http import body
from ..validation import DUP_MSG, SHEETS, check_suivi, check_unique_suivi, clean, to_doc

MAX_MULTI = 50   # enquêteurs maximum par saisie groupée
MAX_ZDA = 200    # ZDA maximum par affectation groupée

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
    if session.get("role") != "superviseur" or name != "suivi":   # l'observateur (lecture seule) ne modifie rien
        abort(403)
    if rid is not None:
        row = db.suivi.find_one({"_id": rid}, {"ZDA": 1})
        if not row or not db.affectation.count_documents({"Supervisor": session["name"], "ZDA": row["ZDA"]}, limit=1):
            abort(403)


@bp.get("/api/data")
@auth
def data():
    version = rev.current()   # lu AVANT les données : une écriture survenue entre-temps sera détectée au sondage suivant
    cache = current_app.extensions["rga.data_cache"]
    # clé = révision + périmètre : l'administrateur et l'observateur voient tout, chaque superviseur seulement ses données
    key = (version, "tout" if session.get("role") in ("admin", "observateur") else "sup:" + str(session.get("sup")))
    hit = cache.get(key)
    if hit is None:
        hit = current_app.json.dumps(build_data(version)).encode("utf-8")
        cache.put(key, hit)
    return current_app.response_class(hit, mimetype="application/json")


def build_data(version):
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
    return dict(ref=ref, suivi=suivi, affectation=aff, rev=version)


@bp.post("/api/suivi/multi")
@auth
def add_multi():
    """Saisie groupée : une date + une ZDA, puis le nombre d'entretiens de plusieurs enquêteurs.

    Tout ou rien : chaque ligne est entièrement validée (mêmes règles qu'une saisie simple) avant la moindre écriture.
    """
    d = body()
    lignes = d.get("lignes")
    if not isinstance(lignes, list) or not 1 <= len(lignes) <= MAX_MULTI:
        raise ValidationError(f"Saisissez entre 1 et {MAX_MULTI} enquêteurs")
    guard("suivi")
    docs, vus = [], set()
    for k, l in enumerate(lignes, 1):
        if not isinstance(l, dict):
            raise ValidationError(f"Ligne {k} : champs invalides ou manquants")
        try:
            vals = clean("suivi", {"date_jour": d.get("date_jour"), "Delegation": d.get("Delegation"), "ZDA": d.get("ZDA"),
                                   "Interviewer": l.get("Interviewer"), "nbre_Entretien": l.get("nbre_Entretien")})
            check_suivi(vals, mine())
            check_unique_suivi(vals)   # une seule saisie par enquêteur, date et ZDA
        except ValidationError as e:
            raise ValidationError(f"Ligne {k} : {e}")
        if vals[3].lower() in vus:
            raise ValidationError(f"Ligne {k} : enquêteur en double ({vals[3]})")
        vus.add(vals[3].lower())
        docs.append(to_doc("suivi", vals))
    try:
        db.suivi.insert_many(docs)
    except BulkWriteError as e:
        # Saisie concurrente : un doublon est apparu entre la vérification et l'écriture (index unique).
        # On retire ce qui a déjà été écrit pour rester « tout ou rien ».
        faites = [d["_id"] for d in docs[:e.details.get("nInserted", 0)]]
        if faites:
            db.suivi.delete_many({"_id": {"$in": faites}})
        if any(w.get("code") == 11000 for w in e.details.get("writeErrors", [])):
            raise ValidationError("Une saisie existe déjà pour l’un de ces enquêteurs à cette date et pour cette ZDA")
        raise
    rev.bump()
    return jsonify(ok=True, n=len(docs))


@bp.post("/api/affectation/multi")
@auth
def add_affectation_multi():
    """Affecte plusieurs ZDA d'un secteur au même superviseur, à la même date.

    Administrateur uniquement. Tout ou rien : chaque ZDA est entièrement validée (mêmes règles qu'une affectation simple,
    plus : la ZDA doit exister dans le référentiel et ne pas être répétée) avant la moindre écriture.
    """
    guard("affectation")
    d = body()
    zs = d.get("zda")
    if not isinstance(zs, list) or not 1 <= len(zs) <= MAX_ZDA:
        raise ValidationError(f"Sélectionnez entre 1 et {MAX_ZDA} ZDA")
    docs, vus = [], set()
    for z in zs:
        try:
            vals = clean("affectation", {"Jour": d.get("Jour"), "Delegation": d.get("Delegation"), "Secteur": d.get("Secteur"),
                                         "ZDA": z, "Supervisor": d.get("Supervisor")})
        except ValidationError as e:
            raise ValidationError(f"ZDA {z} : {e}")
        if vals[3] in vus:
            raise ValidationError(f"ZDA {vals[3]} en double")
        if not db.zda.count_documents({"code": vals[3]}, limit=1):
            raise ValidationError(f"ZDA {vals[3]} inconnue")
        vus.add(vals[3])
        docs.append(to_doc("affectation", vals))
    db.affectation.insert_many(docs)
    rev.bump()
    return jsonify(ok=True, n=len(docs))


@bp.post("/api/<name>")
@auth
def add(name):
    if name not in SHEETS:
        return jsonify(error="Inconnu"), 404
    guard(name)
    vals = clean(name, body())
    if name == "suivi":
        check_suivi(vals, mine())
        check_unique_suivi(vals)
    try:
        res = db[name].insert_one(to_doc(name, vals))
    except DuplicateKeyError:   # saisie concurrente (index unique du suivi)
        raise ValidationError(DUP_MSG.format(vals[3]))
    rev.bump()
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
        check_unique_suivi(vals, exclude=oid)   # la ligne modifiée ne compte pas comme doublon d'elle-même
    try:
        matched = db[name].update_one({"_id": oid}, {"$set": to_doc(name, vals)}).matched_count
    except DuplicateKeyError:
        raise ValidationError(DUP_MSG.format(vals[3]))
    if not matched:
        return jsonify(error="Inconnu"), 404
    rev.bump()
    return jsonify(ok=True)


@bp.delete("/api/<name>/<rid>")
@auth
def delete(name, rid):
    if name not in SHEETS:
        return jsonify(error="Inconnu"), 404
    oid = to_oid(rid)
    guard(name, oid)
    db[name].delete_one({"_id": oid})
    rev.bump()
    return jsonify(ok=True)
