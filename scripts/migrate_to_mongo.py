"""Migration unique : suivi_rga.xlsx + users.json  ->  MongoDB.

Usage (depuis la racine du projet) :
    python scripts/migrate_to_mongo.py            # refuse d'ecraser des donnees existantes
    python scripts/migrate_to_mongo.py --drop     # vide les collections puis reimporte
    python scripts/migrate_to_mongo.py --dry-run  # affiche seulement ce qui serait importe

Variables : MONGO_URI, MONGO_DB (lues aussi depuis .env), XLSX_PATH, USERS_PATH.
"""
import os, sys, json, datetime as dt
from openpyxl import load_workbook

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # racine du projet
sys.path.insert(0, BASE)
from rga.config import read_dotenv   # meme lecture du .env que l'application (commentaires en fin de ligne ignores)

def load_env(path):
    for k, v in read_dotenv(path).items():
        os.environ.setdefault(k, v)

def to_dt(v):
    if isinstance(v, dt.datetime): return dt.datetime(v.year, v.month, v.day)
    if isinstance(v, dt.date): return dt.datetime(v.year, v.month, v.day)
    return v

def sheet_rows(wb, name, cols):
    out = []
    for r in wb[name].iter_rows(min_row=2, max_col=len(cols), values_only=True):
        if any(v not in (None, "") for v in r):
            d = dict(zip(cols, r)); d[cols[0]] = to_dt(d[cols[0]])
            out.append(d)
    return out

def ref_rows(wb):
    rows = list(wb["db"].iter_rows(min_row=2, values_only=True))
    def pick(keys, idx):
        return [dict(zip(keys, [r[i] for i in idx])) for r in rows if r[idx[0]] is not None]
    return dict(
        supervisors=pick(["code", "nom", "email", "gsm"], [0, 1, 2, 3]),
        interviewers=pick(["code_s", "code", "nom"], [5, 6, 7]),
        sectors=pick(["deleg", "code", "nom"], [9, 10, 11]),
        delegations=pick(["code", "nom"], [13, 14]),
        zda=pick(["sect", "code", "expl"], [16, 17, 18]))

def extract(xlsx, users_path):
    wb = load_workbook(xlsx, read_only=True, data_only=True)
    data = dict(
        suivi=sheet_rows(wb, "suivi", ["date_jour", "Delegation", "ZDA", "Interviewer", "nbre_Entretien"]),
        affectation=sheet_rows(wb, "affectation", ["Jour", "Delegation", "Secteur", "ZDA", "Supervisor"]),
        **ref_rows(wb))
    wb.close()
    users = []
    try:
        raw = json.load(open(users_path, encoding="utf-8"))
        users = [{"code": c, "hash": u["hash"]} for c, u in raw.items()]
    except (OSError, ValueError):
        pass   # fichier absent ou vide : aucun compte superviseur a migrer
    data["users"] = users
    return data

if __name__ == "__main__":
    load_env(os.path.join(BASE, ".env"))
    xlsx = os.environ.get("XLSX_PATH", os.path.join(BASE, "suivi_rga.xlsx"))
    users_path = os.environ.get("USERS_PATH", os.path.join(BASE, "users.json"))
    data = extract(xlsx, users_path)
    print("A importer :", {k: len(v) for k, v in data.items()})
    if "--dry-run" in sys.argv:
        sys.exit(0)

    from pymongo import MongoClient
    db = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017"), serverSelectionTimeoutMS=5000)[os.environ.get("MONGO_DB", "rga")]
    existing = {k: db[k].count_documents({}) for k in data}
    if any(existing.values()):
        if "--drop" not in sys.argv:
            sys.exit(f"Collections deja remplies {existing}. Relancez avec --drop pour les remplacer.")
        for k in data: db[k].drop()
    for k, rows in data.items():
        if rows: db[k].insert_many(rows, ordered=True)     # l'ordre d'insertion = ordre des lignes Excel
    db.meta.update_one({"_id": "rev"}, {"$inc": {"n": 1}}, upsert=True)   # invalide les caches de l'application et recharge les navigateurs
    # verification
    for k, rows in data.items():
        n = db[k].count_documents({})
        print(f"{k:14s} excel/json={len(rows):5d}  mongo={n:5d}  {'OK' if n == len(rows) else 'ECART !'}")
