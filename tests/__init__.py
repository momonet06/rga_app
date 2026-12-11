"""Initialisation des tests : base MongoDB factice en mémoire et hachage de mots de passe léger.

- Par défaut, les tests n'ouvrent JAMAIS de connexion MongoDB, même si `pymongo` est installé (c'est le cas avec requirements.txt).
  Avant, le faux n'était utilisé que si `pymongo` était absent : avec `pip install -r requirements.txt`, chaque test attendait ~12 s
  un MongoDB local (la suite ne se terminait pas) et, si un MongoDB tournait, y écrivait des données de test.
  Pour tester volontairement contre un vrai MongoDB : RGA_TEST_REAL_MONGO=1 (base jetable uniquement).
- Werkzeug hache par défaut avec scrypt (~110 ms) et chaque test en calcule plusieurs : ici un PBKDF2 léger (les tests ne
  vérifient pas la force du hachage ; la production garde le défaut).
"""
import os
from functools import partial

if os.environ.get("RGA_TEST_REAL_MONGO") != "1":
    from tests import fakes
    fakes.install()

import werkzeug.security as _security  # noqa: E402

_security.generate_password_hash = partial(_security.generate_password_hash, method="pbkdf2:sha256:1000")
