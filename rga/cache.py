"""Cache mémoire des réponses JSON lourdes (par processus).

Après chaque écriture, tous les navigateurs connectés rechargent `/api/data`. Sans cache, chacun refait toutes les lectures MongoDB.
La clé contient la révision des données (rev) et le périmètre de l'utilisateur : une écriture change la révision, donc invalide
tout d'un coup. Le TTL limite l'effet d'une modification du référentiel faite à la main dans MongoDB (qui ne change pas la révision).
"""
import threading
import time


class PayloadCache:
    def __init__(self, ttl=60, max_items=32):
        self.ttl, self.max_items = ttl, max_items
        self._d = {}   # clé -> (instant, octets)
        self._mutex = threading.Lock()

    def get(self, key):
        with self._mutex:
            item = self._d.get(key)
            if item and time.monotonic() - item[0] < self.ttl:
                return item[1]
            self._d.pop(key, None)
            return None

    def put(self, key, value):
        with self._mutex:
            self._d[key] = (time.monotonic(), value)
            while len(self._d) > self.max_items:   # borne la mémoire : retire le plus ancien
                self._d.pop(min(self._d, key=lambda k: self._d[k][0]))

    def clear(self):
        with self._mutex:
            self._d.clear()
