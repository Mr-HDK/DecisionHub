# Compte rendu de phase 1

## Fonctionnalités terminées

Socle Django, configurations séparées, PostgreSQL/Docker Compose, modèles métier, migrations, authentification locale, accès par comité, gestion des comités et membres, audit initial, endpoints santé/disponibilité, tableau de bord, design system responsive, pages d’erreur et données de démonstration.

## Commandes

```bash
docker compose up --build -d
docker compose exec web python manage.py seed_demo
docker compose exec web python manage.py test --settings=config.settings.test
```

## Migrations

`governance.0001_initial` crée les entités et index de la phase 1. La migration a été appliquée avec succès en local.

## Tests

9 tests exécutés, 9 réussis : santé, disponibilité, redirection d’authentification, visibilité par comité, refus inter-comités, rôles lecteur/secrétaire, création réservée au superutilisateur et validations métier.

## Revue visuelle

Ordinateur 1440×900 et mobile 390×844 : aucun débordement horizontal et aucune erreur console. Les captures sont dans `output/playwright/`.

## Validation finale

Docker Compose a été construit et démarré avec PostgreSQL 17, migrations automatiques et Gunicorn. Les endpoints répondent sur la pile conteneurisée. Les résolutions 1440×900, 1024×768 et 390×844 ont été contrôlées sans erreur console ni débordement restant.

## Limites et risques

- OIDC/Keycloak, notifications, stockage documentaire durci et Kubernetes appartiennent aux phases suivantes.
- Le secret de développement et le compte de démonstration ne doivent jamais être réutilisés en production.
- La chaîne CSS est volontairement sans dépendance de compilation en phase 1 ; les tokens permettent une migration sans refonte.
- Une validation complémentaire restera nécessaire sur l’hôte Kubernetes cible en phase 3.

## Prochaine étape

Poursuivre la phase 2 avec les participants, le procès-verbal et les exports avancés.

