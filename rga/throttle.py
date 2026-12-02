"""Limiteur de tentatives (en mémoire, par processus).

Render : démarrer gunicorn avec UN seul worker (`--workers 1 --threads 4`) pour que le compteur soit exact.
Avec plusieurs workers, prévoir un stockage partagé (Redis / MongoDB TTL).
"""
import threading

from . import clock


class Throttle:
    def __init__(self, max_fails=5, lock_seconds=300, max_keys=5000):
        self.max_fails, self.lock_seconds, self.max_keys = max_fails, lock_seconds, max_keys
        self._d = {}   # clé -> (échecs, verrouillé jusqu'à)
        self._mutex = threading.Lock()

    def retry_after(self, key):
        """Secondes restantes avant la fin du verrou (0 si la clé n'est pas verrouillée)."""
        with self._mutex:
            _, until = self._d.get(key, (0, 0))
            return max(0.0, until - clock.now())

    def fail(self, key):
        with self._mutex:
            n, _ = self._d.get(key, (0, 0))
            n += 1
            self._d[key] = (n, clock.now() + self.lock_seconds if n >= self.max_fails else 0)
            if len(self._d) > self.max_keys:   # borne la mémoire : purge les verrous expirés
                now = clock.now()
                for k in [k for k, (_, u) in self._d.items() if u < now]:
                    self._d.pop(k, None)

    def reset(self, key):
        with self._mutex:
            self._d.pop(key, None)
