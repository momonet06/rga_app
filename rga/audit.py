"""Piste d'audit des saisies (suivi, affectations) : qui a créé, modifié ou supprimé quoi, et quand.

Chaque écriture ajoute UNE entrée dans la collection `audit` (l'application ne la modifie ni ne la supprime jamais) :
    at (UTC) · actor (code du compte : S01…, admin) · actor_name · role · action (create | update | delete) · sheet · ref (id de la ligne)
    · create : `after` (valeurs saisies) · delete : `before` (valeurs supprimées) · update : `changes` {champ: [avant, après]}
    · batch : identifiant commun aux lignes d'une même saisie groupée.
Les lignes elles-mêmes portent aussi created_by / created_at / updated_by / updated_at (jamais envoyés au navigateur ni exportés
dans les feuilles de données : seul le journal les détaille).

Limite connue : l'entrée est écrite APRÈS la ligne (pas de transaction multi-documents). Si cette écriture échoue (MongoDB
indisponible entre les deux), la modification est conservée et l'entrée complète est écrite dans les journaux de l'application
(`audit_ecriture_echec`, ERROR), pour qu'aucune trace ne se perde en silence.
"""
import datetime as dt
import json
import uuid

from flask import current_app, session
from pymongo.errors import PyMongoError

from . import clock
from .ctx import db
from .validation import SHEETS

ACTIONS = ("create", "update", "delete")
ACTIONS_FR = {"create": "Création", "update": "Modification", "delete": "Suppression"}


def now_utc():
    return dt.datetime.fromtimestamp(clock.now(), dt.timezone.utc).replace(tzinfo=None)   # comme les dates BSON : UTC, sans fuseau


def actor():
    """(code, nom, rôle) du compte connecté. Seuls l'administrateur et les superviseurs peuvent écrire."""
    if session.get("role") == "superviseur":
        return session.get("sup"), session.get("name"), "superviseur"
    return "admin", "Administrateur", "admin"


def new_batch():
    return uuid.uuid4().hex[:12]


def stamp_new(doc):
    code, t = actor()[0], now_utc()
    doc.update(created_by=code, created_at=t, updated_by=code, updated_at=t)


def stamp_update(doc):
    doc.update(updated_by=actor()[0], updated_at=now_utc())


def _plain(v):
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time(0) else v.isoformat()
    return v.isoformat() if isinstance(v, dt.date) else v


def snapshot(sheet, doc):
    """Valeurs métier d'une ligne (colonnes de la feuille seulement), en types simples (dates ISO)."""
    return {c: _plain(doc.get(c)) for c in SHEETS[sheet]["cols"]}


def entry(action, sheet, ref, before=None, after=None, batch=None):
    """Entrée de journal, ou None si une modification ne change aucune valeur."""
    code, name, role = actor()
    e = {"at": now_utc(), "actor": code, "actor_name": name, "role": role, "action": action, "sheet": sheet, "ref": str(ref)}
    if batch:
        e["batch"] = batch
    if action == "create":
        e["after"] = snapshot(sheet, after)
    elif action == "delete":
        e["before"] = snapshot(sheet, before)
    else:
        b, a = snapshot(sheet, before), snapshot(sheet, after)
        e["changes"] = {k: [b[k], a[k]] for k in a if b[k] != a[k]}
        if not e["changes"]:
            return None
    return e


def record(entries):
    """Écrit les entrées (liste, éventuellement avec des None). Ne lève jamais : voir « limite connue » en tête de module."""
    entries = [e for e in entries if e]
    if not entries:
        return
    try:
        db.audit.insert_many(entries)
    except PyMongoError as exc:
        current_app.logger.error("audit_ecriture_echec erreur=%s entrees=%s", exc, json.dumps(entries, default=str, ensure_ascii=False))


def summary(e):
    """Résumé lisible d'une entrée (export Excel) : « ZDA=101 ; nbre_Entretien=4 » ou « nbre_Entretien : 4 → 9 »."""
    if e.get("changes") is not None:
        return " ; ".join(f"{k} : {'∅' if a is None else a} → {'∅' if b is None else b}" for k, (a, b) in e["changes"].items())
    return " ; ".join(f"{k}={v}" for k, v in (e.get("after") or e.get("before") or {}).items())
