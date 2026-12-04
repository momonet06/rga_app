"""Limiteur de tentatives (en mémoire, par processus).

Render : démarrer gunicorn avec UN seul worker (`--workers 1 --threads 4`) pour que le compteur soit exact.
Avec plusieurs workers, prévoir un stockage partagé (Redis / MongoDB TTL).

Chaque clé a son propre compteur : un succès ne remet à zéro que la clé qu'on lui passe.
"""
import threading

from . import clock


class Throttle:
    def __init__(self, max_fails=5, lock_seconds=300, window=900, max_keys=5000):
        self.max_fails, self.lock_seconds, self.window, self.max_keys = max_fails, lock_seconds, window, max_keys
        self._d = {}   # clé -> (échecs, verrouillé jusqu'à, début de la fenêtre)
        self._mutex = threading.Lock()

    def retry_after(self, *keys):
        """Secondes restantes avant la fin du verrou le plus long parmi les clés (0 si aucune n'est verrouillée)."""
        with self._mutex:
            now = clock.now()
            return max([0.0] + [self._d.get(k, (0, 0, 0))[1] - now for k in keys])

    def fail(self, key, max_fails=None):
        """Compte un échec. `max_fails` : seuil propre à cette clé (défaut : celui du limiteur)."""
        limit = max_fails or self.max_fails
        with self._mutex:
            now = clock.now()
            n, until, start = self._d.get(key, (0, 0, now))
            if (until and until <= now) or now - start > self.window:   # verrou expiré ou fenêtre écoulée : on repart de zéro
                n, until, start = 0, 0, now
            n += 1
            self._d[key] = (n, now + self.lock_seconds if n >= limit else until, start)
            if len(self._d) > self.max_keys:   # borne la mémoire : purge les entrées périmées
                for k in [k for k, (_, u, s) in self._d.items() if u < now and now - s > self.window]:
                    self._d.pop(k, None)

    def reset(self, key):
        with self._mutex:
            self._d.pop(key, None)
