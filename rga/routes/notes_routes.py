"""Notation mensuelle de l'équipe (superviseurs, chauffeurs, enquêteurs) et gestion des chauffeurs.

- L'administrateur note tout le monde ; un superviseur note SES chauffeurs et SES enquêteurs (ceux dont `code_s` est le sien).
- Collection `notes` : une note par personne et par mois (index unique mois + rôle + clé). Le total et la catégorie sont calculés ici.
- Chaque note porte `createdBy` / `createdAt` (premier enregistrement) et `updatedBy` / `updatedAt` (dernier enregistrement) :
  { code, nom, role } de la personne connectée, et date en secondes depuis l'epoch.
- Collection `notes_history` : journal en ajout seul. Une entrée par création, modification ou suppression (y compris la
  suppression d'un chauffeur), avec les valeurs avant / après, l'auteur (`changedBy`) et la date (`changedAt`). Jamais modifiée.
- Collection `drivers` : référentiel des chauffeurs (code C01, C02…, `code_s` = leur superviseur). Un superviseur a 0, 1 ou plusieurs
  chauffeurs ; seul l'administrateur les ajoute, les rattache à un superviseur ou les supprime.
"""
import datetime as dt
import io
import re

from flask import Blueprint, abort, current_app, jsonify, request, send_file, session
from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError, PyMongoError

from .. import clock, notes as N, pdf
from ..auth import admin, auth
from ..ctx import db
from ..db import CI
from ..exc import ValidationError
from ..http import body

bp = Blueprint("notes", __name__)

VALUE_FIELDS = ("presence", "rentabilite", "qualite", "samedis", "jours", "total", "categorie")
NOTE_FIELDS = VALUE_FIELDS + ("createdBy", "createdAt", "updatedBy", "updatedAt")
HISTORY_FIELDS = ("mois", "role", "cle", "code", "nom", "groupe", "action", "before", "after", "changedBy", "changedAt", "reason")
HISTORY_LIMIT = 200


def actor():
    """Qui effectue l'action (enregistré dans createdBy / updatedBy et dans l'historique)."""
    return {"code": session.get("sup") or "admin", "nom": session.get("name") or "", "role": session.get("role")}


def values(doc):
    """Valeurs d'une note (sans les métadonnées) : c'est ce qui est comparé et conservé dans l'historique."""
    return {k: doc[k] for k in VALUE_FIELDS if k in doc} if doc else None


def public(n):
    out = {k: n.get(k) for k in NOTE_FIELDS if k in n}
    if n.get("role") == "chauffeur":   # les chauffeurs n'ont pas de catégorie (anciennes notes comprises)
        out.pop("categorie", None)
    if "updatedBy" not in out and n.get("par"):   # notes enregistrées avant l'ajout de createdBy / updatedBy
        out["updatedBy"], out["updatedAt"] = {"nom": n["par"]}, n.get("maj")
    return out


def log_history(action, mois, role, cle, ident, before, after, who, now, reason=None):
    """Ajoute une entrée au journal. `ident` : document portant code / nom / groupe de la personne notée."""
    entry = {"mois": mois, "role": role, "cle": cle, "code": ident.get("code", ""), "nom": ident.get("nom", ""), "groupe": ident.get("groupe", ""),
             "action": action, "before": before, "after": after, "changedBy": who, "changedAt": now}
    if reason:
        entry["reason"] = reason
    try:
        db.notes_history.insert_one(entry)
    except PyMongoError:   # la note est déjà enregistrée : on journalise l'incident plutôt que d'afficher une erreur trompeuse
        current_app.logger.exception("Historique des notes : écriture impossible")


def roles_allowed():
    return N.RATES["admin" if session.get("role") == "admin" else "superviseur"]


def equipe():
    """Personnes que l'utilisateur connecté a le droit de noter, triées par rôle puis par code superviseur."""
    adm = session.get("role") == "admin"
    sups = {s["code"]: s.get("nom", "") for s in db.supervisors.find()}
    out = []

    def add(role, code, cle, nom, groupe="", sup=""):
        out.append({"role": role, "cle": cle, "code": code, "nom": nom or "", "groupe": groupe, "sup": sup})

    if adm:
        for s in db.supervisors.find().sort("_id", ASCENDING):
            add("superviseur", s["code"], s["code"], s.get("nom"))
    for d in db.drivers.find().sort("_id", ASCENDING):
        if not adm and d.get("code_s") != session.get("sup"):   # un superviseur ne voit que ses chauffeurs
            continue
        add("chauffeur", d["code"], d["code"], d.get("nom"), sups.get(d.get("code_s"), "Sans superviseur"), d.get("code_s") or "")
    for i in db.interviewers.find({} if adm else {"code_s": session.get("sup")}):
        code = i.get("code") if i.get("code") not in (None, "") else i.get("nom")
        if code in (None, ""):
            continue
        add("enqueteur", str(code), f'{i.get("code_s", "")}:{code}', i.get("nom"), sups.get(i.get("code_s"), "Sans superviseur"), i.get("code_s") or "")
    rang = {r: k for k, r in enumerate(N.ROLES)}

    def naturel(s):   # E2 avant E10
        return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]

    def clef(p):   # par rôle, puis par code superviseur (les personnes sans superviseur à la fin), puis par code
        s = p["code"] if p["role"] == "superviseur" else p["sup"]
        return (rang[p["role"]], s == "", naturel(s), naturel(p["code"]), p["nom"].lower())

    out.sort(key=clef)
    return out


def with_notes(mois):
    notes = {(n["role"], n["cle"]): n for n in db.notes.find({"mois": mois})}
    eq = equipe()
    for p in eq:
        n = notes.get((p["role"], p["cle"]))
        p["note"] = public(n) if n else None
    return eq


def month_arg(src):
    return N.clean_month(src.get("mois") or N.month_now(clock.now()))


def person(role, cle):
    """La personne à noter, après contrôle des droits (403 si le rôle n'est pas permis, 404 si elle ne fait pas partie du périmètre)."""
    if role not in N.ROLES:
        raise ValidationError("Rôle invalide")
    if role not in roles_allowed():
        abort(403)
    for p in equipe():
        if p["role"] == role and p["cle"] == cle:
            return p
    abort(404)


@bp.get("/api/notes")
@auth
def notes_list():
    mois = month_arg(request.args)
    return jsonify(mois=mois, role=session.get("role"), peut=list(roles_allowed()), maintenant=N.month_now(clock.now()),
                   categories=[{"cat": c, "de": lo, "a": hi} for c, lo, hi in N.CATEGORIES], equipe=with_notes(mois),
                   bareme=N.BAREME, samedis_max=N.SAMEDIS_MAX, jours_ref=N.JOURS_REF, jours_max=N.days_in_month(mois), total=N.TOTAL, total_chauffeur=N.TOTAL_CHAUFFEUR)


@bp.put("/api/notes")
@auth
def note_save():
    d = body()
    mois = N.clean_month(d.get("mois"))
    N.check_not_future(mois, N.month_now(clock.now()))
    role, cle = str(d.get("role", "")), str(d.get("cle", ""))
    p = person(role, cle)
    vals = N.clean_note(role, d, mois)
    key = {"mois": mois, "role": role, "cle": cle}
    old = db.notes.find_one(key)
    if old and values(old) == values(vals):   # rien n'a changé : ni écriture, ni nouvelle entrée d'historique
        return jsonify(ok=True, changed=False, note=public(old))
    who, now = actor(), clock.now()
    doc = {**vals, "code": p["code"], "nom": p["nom"], "groupe": p["groupe"], "updatedBy": who, "updatedAt": now}
    create = {"createdBy": who, "createdAt": now}   # n'est écrit qu'à la création de la note
    try:
        db.notes.update_one(key, {"$set": doc, "$setOnInsert": create}, upsert=True)
    except DuplicateKeyError:   # deux enregistrements simultanés : la ligne existe maintenant, on la met simplement à jour
        db.notes.update_one(key, {"$set": doc})
    log_history("update" if old else "create", mois, role, cle, doc, values(old), values(doc), who, now)
    return jsonify(ok=True, changed=True, note=public(db.notes.find_one(key)))


@bp.delete("/api/notes")
@auth
def note_delete():
    mois = N.clean_month(request.args.get("mois"))
    N.check_not_future(mois, N.month_now(clock.now()))
    role, cle = request.args.get("role", ""), request.args.get("cle", "")
    person(role, cle)
    key = {"mois": mois, "role": role, "cle": cle}
    old = db.notes.find_one(key)
    if old:
        db.notes.delete_one(key)
        log_history("delete", mois, role, cle, old, values(old), None, actor(), clock.now())
    return jsonify(ok=True)


@bp.get("/api/notes/history")
@auth
def notes_history():
    """Journal des notes, du plus récent au plus ancien. Filtres : `mois` ; `role` + `cle` (une personne, droits contrôlés).
    Sans personne précisée, un superviseur ne voit que les entrées des personnes qu'il a le droit de noter."""
    flt = {}
    if request.args.get("mois"):
        flt["mois"] = N.clean_month(request.args["mois"])
    role, cle = request.args.get("role"), request.args.get("cle")
    allowed = None
    if role is not None or cle is not None:
        person(role or "", cle or "")
        flt.update(role=role, cle=cle)
    elif session.get("role") != "admin":
        allowed = {(p["role"], p["cle"]) for p in equipe()}
    out = []
    for h in db.notes_history.find(flt).sort("changedAt", DESCENDING):
        if allowed is not None and (h.get("role"), h.get("cle")) not in allowed:
            continue
        out.append({k: h.get(k) for k in HISTORY_FIELDS if k in h})
        if len(out) >= HISTORY_LIMIT:
            break
    return jsonify(historique=out)


@bp.get("/api/notes/pdf")
@auth
def notes_pdf():
    mois = month_arg(request.args)
    eq = with_notes(mois)
    now = dt.datetime.fromtimestamp(clock.now(), N.TUNIS)
    data = pdf.build(mois, eq, session.get("name") or "", now)
    return send_file(io.BytesIO(data), mimetype="application/pdf", as_attachment=True, download_name=f"notes_{mois}.pdf")


def clean_sup(v):
    """Code d'un superviseur existant (un chauffeur est toujours rattaché à un superviseur)."""
    code_s = str(v or "").strip()
    if not code_s:
        raise ValidationError("Choisissez le superviseur du chauffeur")
    if not db.supervisors.count_documents({"code": code_s}, limit=1):
        raise ValidationError("Superviseur inconnu")
    return code_s


@bp.post("/api/drivers")
@admin
def driver_add():
    d = body()
    nom = " ".join(str(d.get("nom", "")).split())
    if not nom:
        raise ValidationError("Le nom du chauffeur est obligatoire")
    if len(nom) > 60:
        raise ValidationError("Nom trop long (60 caractères maximum)")
    if db.drivers.count_documents({"nom": nom}, limit=1, collation=CI):
        raise ValidationError("Ce chauffeur existe déjà")
    code_s = clean_sup(d.get("code_s"))
    for _ in range(3):
        nums = [int(m.group(1)) for c in db.drivers.distinct("code") if (m := re.fullmatch(r"C(\d+)", str(c)))]
        code = f"C{max(nums, default=0) + 1:02d}"
        try:
            db.drivers.insert_one({"code": code, "nom": nom, "code_s": code_s})
            return jsonify(ok=True, code=code)
        except DuplicateKeyError:   # ajout simultané : on recalcule le prochain code
            continue
    raise ValidationError("Ajout impossible, réessayez")


@bp.put("/api/drivers/<code>")
@admin
def driver_move(code):
    """Rattache un chauffeur à un autre superviseur (ses notes restent attachées au chauffeur)."""
    code_s = clean_sup(body().get("code_s"))
    if not db.drivers.count_documents({"code": code}, limit=1):
        return jsonify(error="Inconnu"), 404
    db.drivers.update_one({"code": code}, {"$set": {"code_s": code_s}})
    return jsonify(ok=True)


@bp.delete("/api/drivers/<code>")
@admin
def driver_del(code):
    if not db.drivers.count_documents({"code": code}, limit=1):
        return jsonify(error="Inconnu"), 404
    db.drivers.delete_one({"code": code})
    gone = list(db.notes.find({"role": "chauffeur", "cle": code}))
    db.notes.delete_many({"role": "chauffeur", "cle": code})   # les notes d'un chauffeur supprimé disparaissent avec lui…
    who, now = actor(), clock.now()
    for n in gone:                                             # …mais l'historique, lui, est conservé
        log_history("delete", n["mois"], "chauffeur", code, n, values(n), None, who, now, reason="Chauffeur supprimé")
    return jsonify(ok=True)
