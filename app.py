"""Point d'entrée : `gunicorn app:app` (compatible avec l'ancienne commande de démarrage Render)."""
import os

from rga import create_app

app = create_app()

if __name__ == "__main__":
    if os.environ.get("APP_PASSWORD", "changeme") == "changeme":
        print("ATTENTION: mot de passe par defaut (changeme). Definissez APP_PASSWORD.")
    cfg = app.extensions["rga.settings"]
    app.run(host=cfg.host, port=cfg.port)
