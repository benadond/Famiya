# passenger_wsgi.py
# Point d'entrée pour Passenger (o2switch / cPanel "Setup Python App").
# Passenger cherche un objet WSGI nommé "application" dans ce fichier.

from app import app as application  # noqa: F401
