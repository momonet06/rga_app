"""Horloge centralisée (remplaçable dans les tests pour simuler l'écoulement du temps)."""
import time


def now() -> float:
    return time.time()
