"""Lecture du tableau de bord et CRUD des collections `suivi` et `affectation`."""
from bson import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, abort, current_app, jsonify, session
from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import BulkWriteError, DuplicateKeyError

import datetime as dt
from collections import Counter

from .. import audit, rev
from ..auth import auth, mine
from ..ctx import db
from ..exc import ValidationError
from ..http import body
from ..validation import DUP_MSG, SHEETS, check_affectation, check_suivi, check_unique_suivi, clean, delegation_exists, preload_zda, to_doc, validate_suivi_lines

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


REF_TTL = 300   # secondes : une modification du référentiel faite à la main dans MongoDB apparaît au plus tard après ce délai (ou au redémarrage)


def load_ref():
    """Lecture directe de MongoDB : cinq collections complètes."""
    return dict(
        supervisors=coll("supervisors", ["code", "nom", "email", "gsm"]),
        interviewers=coll("interviewers", ["code_s", "code", "nom"]),
        sectors=coll("sectors", ["deleg", "code", "nom"]),
        delegations=coll("delegations", ["code", "nom"]),
        zda=coll("zda", ["sect", "code", "expl"]))


def read_ref():
    """Référentiel (superviseurs, enquêteurs, secteurs, délégations, ZDA), gardé en mémoire `REF_TTL` secondes.

    Ces cinq collections ne sont écrites par aucune route de l'application (seulement par `scripts/migrate_to_mongo.py` ou à la main
    dans MongoDB) et pourtant, avant ce cache, `/api/data` les relisait en entier pour CHAQUE périmètre (administrateur, observateur,
    chaque superviseur) après CHAQUE écriture. Il n'y a donc aucune invalidation à brancher sur une écriture : l'expiration (TTL)
    est le seul mécanisme, comme pour `/api/carto`.

    Ce qui est gardé est le référentiel COMPLET, identique pour tout le monde (aucune donnée propre à un utilisateur : ni compte,
    ni affectation, ni saisie). Il ne sort jamais tel quel : chaque appelant filtre ensuite selon le rôle (voir `build_data`).
    On renvoie une copie du dictionnaire de premier niveau et les appelants REMPLACENT les listes sans jamais les modifier sur place :
    ce qu'un appelant fait de son résultat ne peut donc pas changer ce que verra le suivant.
    """
    cache = current_app.extensions["rga.ref_cache"]
    snap = cache.get("ref")
    if snap is None:
        snap = load_ref()
        cache.put("ref", snap)
    return dict(snap)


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
    # clé = révision + périmètre : l'administrateur voit tout, l'observateur voit tout SAUF les coordonnées des superviseurs
    # (donc une clé à part : jamais la réponse de l'un servie à l'autre), chaque superviseur seulement ses données
    role = session.get("role")
    key = (version, {"admin": "tout", "observateur": "obs"}.get(role) or "sup:" + str(session.get("sup")))
    hit = cache.get(key)
    if hit is None:
        hit = current_app.json.dumps(build_data(version)).encode("utf-8")
        cache.put(key, hit)
    return current_app.response_class(hit, mimetype="application/json")


def build_data(version):
    ref = read_ref()
    if session.get("role") != "superviseur":
        aff, suivi = read_rows("affectation"), read_rows("suivi")
        if session.get("role") == "observateur":   # lecture seule : pas besoin des coordonnées personnelles des superviseurs
            ref["supervisors"] = [{"code": x["code"], "nom": x["nom"]} for x in ref["supervisors"]]
    else:                                          # le superviseur ne voit que son périmètre, lu directement dans MongoDB
        nom, code = session["name"], session["sup"]
        # Nombre total de ZDA par délégation, calculé AVANT le filtrage : le tableau de bord affiche « ZDA couvertes » sur le total
        # de la délégation, pas sur les seules ZDA du superviseur. Seuls des compteurs sortent d'ici, jamais les ZDA des autres.
        deleg_de = {x["code"]: x["deleg"] for x in ref["sectors"]}
        par_deleg = Counter(deleg_de.get(x["sect"]) for x in ref["zda"])
        # Avant : toutes les lignes de `affectation` et de `suivi` étaient lues puis filtrées en Python, pour CHAQUE superviseur
        # après chaque écriture (N superviseurs = N lectures complètes). Maintenant chacun ne lit que ses lignes (index Supervisor / ZDA).
        aff = read_rows("affectation", {"Supervisor": nom})
        z = {x["ZDA"] for x in aff}
        suivi = read_rows("suivi", {"ZDA": {"$in": list(z)}})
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
    La validation lit la base un nombre fixe de fois (voir `validate_suivi_lines`), quel que soit le nombre de lignes.
    """
    d = body()
    lignes = d.get("lignes")
    if not isinstance(lignes, list) or not 1 <= len(lignes) <= MAX_MULTI:
        raise ValidationError(f"Saisissez entre 1 et {MAX_MULTI} enquêteurs")
    guard("suivi")
    docs = [to_doc("suivi", v) for v in validate_suivi_lines(d, lignes, mine())]
    for x in docs:
        audit.stamp_new(x)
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
    batch = audit.new_batch()
    audit.record([audit.entry("create", "suivi", x["_id"], after=x, batch=batch) for x in docs])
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
    docs, vus, memo, deleg = [], set(), {}, {}

    def deleg_connue(nom):   # la délégation est la même pour toutes les ZDA du lot : une seule requête
        if nom not in deleg:
            deleg[nom] = delegation_exists(nom)
        return deleg[nom]

    candidates = set()
    for z in zs:             # tolérant : une valeur invalide sera refusée plus bas par clean(), dans l'ordre habituel
        try:
            candidates.add(int(z))
        except (TypeError, ValueError, OverflowError):
            pass
    preload_zda(candidates, memo)
    for z in zs:
        try:
            vals = clean("affectation", {"Jour": d.get("Jour"), "Delegation": d.get("Delegation"), "Secteur": d.get("Secteur"),
                                         "ZDA": z, "Supervisor": d.get("Supervisor")}, deleg_connue)
        except ValidationError as e:
            raise ValidationError(f"ZDA {z} : {e}")
        if vals[3] in vus:
            raise ValidationError(f"ZDA {vals[3]} en double")
        check_affectation(vals, memo)   # ZDA du référentiel, délégation de cette ZDA, superviseur existant
        vus.add(vals[3])
        docs.append(to_doc("affectation", vals))
        audit.stamp_new(docs[-1])
    db.affectation.insert_many(docs)
    batch = audit.new_batch()
    audit.record([audit.entry("create", "affectation", x["_id"], after=x, batch=batch) for x in docs])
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
    else:
        check_affectation(vals)
    doc = to_doc(name, vals)
    audit.stamp_new(doc)
    try:
        res = db[name].insert_one(doc)
    except DuplicateKeyError:   # saisie concurrente (index unique du suivi)
        raise ValidationError(DUP_MSG.format(vals[3]))
    audit.record([audit.entry("create", name, res.inserted_id, after=doc)])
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
    else:
        check_affectation(vals)
    doc = to_doc(name, vals)
    audit.stamp_update(doc)
    try:   # find_one_and_update : l'instantané « avant » est pris atomiquement avec la modification (pas de lecture séparée)
        before = db[name].find_one_and_update({"_id": oid}, {"$set": doc}, return_document=ReturnDocument.BEFORE)
    except DuplicateKeyError:
        raise ValidationError(DUP_MSG.format(vals[3]))
    if before is None:
        return jsonify(error="Inconnu"), 404
    audit.record([audit.entry("update", name, oid, before=before, after=doc)])
    rev.bump()
    return jsonify(ok=True)


@bp.delete("/api/<name>/<rid>")
@auth
def delete(name, rid):
    if name not in SHEETS:
        return jsonify(error="Inconnu"), 404
    oid = to_oid(rid)
    guard(name, oid)
    before = db[name].find_one_and_delete({"_id": oid})   # la ligne supprimée est conservée dans le journal
    if before:
        audit.record([audit.entry("delete", name, oid, before=before)])
    rev.bump()
    return jsonify(ok=True)
