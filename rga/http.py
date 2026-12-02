"""Petits utilitaires HTTP."""
from flask import request


def body():
    """Corps JSON garanti être un objet (évite les 500 si on envoie une liste ou du texte)."""
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}
