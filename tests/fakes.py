"""Faux `pymongo`/`bson` en mémoire, utilisés uniquement si les vrais paquets ne sont pas installés."""
import itertools
import sys
import types

_counter = itertools.count(1)


class InvalidId(Exception):
    pass


class ObjectId:
    def __init__(self, oid=None):
        if oid is None:
            oid = "%024x" % next(_counter)
        if isinstance(oid, ObjectId):
            oid = oid._v
        if not isinstance(oid, str) or len(oid) != 24 or any(c not in "0123456789abcdef" for c in oid.lower()):
            raise InvalidId(str(oid))
        self._v = oid.lower()

    def __eq__(self, o):
        return isinstance(o, ObjectId) and o._v == self._v

    def __hash__(self):
        return hash(self._v)

    def __lt__(self, o):
        return self._v < o._v

    def __str__(self):
        return self._v


class Cursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, key, direction=1):
        self.docs = sorted(self.docs, key=lambda d: d.get(key), reverse=direction < 0)
        return self

    def limit(self, n):
        self.docs = self.docs[:n] if n else self.docs
        return self

    def __iter__(self):
        return iter(self.docs)


class Collection:
    def __init__(self):
        self.docs = []

    @staticmethod
    def _match(doc, flt, ci=False):
        for k, v in (flt or {}).items():
            dv = doc.get(k)
            if isinstance(v, dict) and "$in" in v:
                pool = v["$in"]
                if ci and isinstance(dv, str):   # collation insensible à la casse
                    pool, dv = [p.lower() if isinstance(p, str) else p for p in pool], dv.lower()
                if dv not in pool:
                    return False
            elif isinstance(v, dict) and any(op in v for op in ("$lt", "$lte", "$gt", "$gte")):
                for op, cmp in (("$lt", lambda a, b: a < b), ("$lte", lambda a, b: a <= b), ("$gt", lambda a, b: a > b), ("$gte", lambda a, b: a >= b)):
                    if op in v and (dv is None or not cmp(dv, v[op])):
                        return False
            elif isinstance(v, dict) and "$ne" in v:
                if dv == v["$ne"]:
                    return False
            elif ci and isinstance(v, str) and isinstance(dv, str):
                if dv.lower() != v.lower():
                    return False
            elif dv != v:
                return False
        return True

    def _find(self, flt, ci=False):
        return [d for d in self.docs if self._match(d, flt, ci)]

    def create_index(self, *a, **k):
        return "idx"

    def find_one(self, flt=None, projection=None, collation=None):
        r = self._find(flt, ci=collation is not None)
        return dict(r[0]) if r else None

    def find(self, flt=None, projection=None, collation=None):
        return Cursor([dict(d) for d in self._find(flt, ci=collation is not None)])

    def insert_one(self, doc):
        doc.setdefault("_id", ObjectId())   # comme pymongo : l'_id est ajouté au document fourni
        self.docs.append(dict(doc))
        return types.SimpleNamespace(inserted_id=doc["_id"])

    def insert_many(self, docs):
        ids = [self.insert_one(d).inserted_id for d in docs]
        return types.SimpleNamespace(inserted_ids=ids)

    def update_one(self, flt, update, upsert=False):
        r = self._find(flt)
        if r:
            r[0].update(update.get("$set", {}))
            for k, v in update.get("$inc", {}).items():
                r[0][k] = r[0].get(k, 0) + v
            return types.SimpleNamespace(matched_count=1)
        if upsert:
            doc = dict(flt)
            doc.update(update.get("$set", {}))
            doc.update(update.get("$setOnInsert", {}))
            for k, v in update.get("$inc", {}).items():
                doc[k] = doc.get(k, 0) + v
            self.insert_one(doc)
        return types.SimpleNamespace(matched_count=0)

    def find_one_and_update(self, flt, update, upsert=False, return_document=False):
        """Comme pymongo : renvoie le document AVANT la modification (return_document=ReturnDocument.AFTER : après) ; None si absent."""
        r = self._find(flt)
        if not r:
            return None
        avant = dict(r[0])
        r[0].update(update.get("$set", {}))
        return dict(r[0]) if return_document else avant

    def find_one_and_delete(self, flt):
        r = self._find(flt)
        if not r:
            return None
        self.docs.remove(r[0])
        return dict(r[0])

    def delete_one(self, flt):
        r = self._find(flt)
        if r:
            self.docs.remove(r[0])

    def delete_many(self, flt):
        for d in self._find(flt):
            self.docs.remove(d)

    def count_documents(self, flt, limit=0, collation=None):
        n = len(self._find(flt, ci=collation is not None))
        return min(n, limit) if limit else n

    def distinct(self, key, flt=None):
        return list(dict.fromkeys(d.get(key) for d in self._find(flt)))


class Database:
    def __init__(self):
        self._c = {}

    def __getitem__(self, name):
        return self._c.setdefault(name, Collection())

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return self[name]


class MongoClient:
    def __init__(self, *a, **k):
        self._dbs = {}

    def __getitem__(self, name):
        return self._dbs.setdefault(name, Database())


def install():
    pm = types.ModuleType("pymongo")
    pm.ASCENDING, pm.DESCENDING, pm.MongoClient = 1, -1, MongoClient
    pm.ReturnDocument = types.SimpleNamespace(BEFORE=False, AFTER=True)
    col = types.ModuleType("pymongo.collation")
    col.Collation = lambda **k: k
    err = types.ModuleType("pymongo.errors")
    err.PyMongoError = type("PyMongoError", (Exception,), {})
    err.DuplicateKeyError = type("DuplicateKeyError", (err.PyMongoError,), {})
    err.ConnectionFailure = type("ConnectionFailure", (err.PyMongoError,), {})
    err.OperationFailure = type("OperationFailure", (err.PyMongoError,), {})
    err.BulkWriteError = type("BulkWriteError", (err.PyMongoError,), {"__init__": lambda self, results: setattr(self, "details", results)})
    bs = types.ModuleType("bson")
    bs.ObjectId = ObjectId
    bse = types.ModuleType("bson.errors")
    bse.InvalidId = InvalidId
    pm.collation, pm.errors, bs.errors = col, err, bse
    sys.modules.update({"pymongo": pm, "pymongo.collation": col, "pymongo.errors": err,
                        "bson": bs, "bson.errors": bse})
