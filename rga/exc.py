"""Exceptions métier : seules celles-ci sont renvoyées telles quelles au client."""


class ValidationError(ValueError):
    """Erreur de saisie dont le message est destiné à l'utilisateur (HTTP 400)."""
