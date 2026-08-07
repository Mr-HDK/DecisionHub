# Installation

## Docker Compose

1. Copier `.env.example` vers `.env` et remplacer la clé de développement.
2. Lancer `docker compose up --build -d`.
3. Exécuter `docker compose exec web python manage.py seed_demo`.
4. Ouvrir `http://localhost:8000`.

Le seed crée un jeu de données neutre et renouvelable. Pour vérifier les parcours :

- utilisateur : `alex.martin` / `OpenSource-Demo-2026!` ;
- administrateur : `admin@example.org` / `OpenSource-Demo-2026!`.

Ce mot de passe commun est réservé au développement et doit être remplacé avant tout déploiement réel.

## Local

Créer un environnement Python 3.12, installer `requirements.txt`, exécuter `python manage.py migrate`, puis `python manage.py runserver`. Sans `DATABASE_URL`, le développement utilise SQLite ; PostgreSQL reste le parcours de référence.
