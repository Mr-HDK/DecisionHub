# Architecture

## Décision

GOVERNANCE est un monolithe Django rendu côté serveur. Ce choix réduit l’exploitation, conserve les autorisations au plus près des données et permet l’enrichissement progressif par HTMX à partir de la phase 2.

## Modules

- `config/` : paramètres séparés développement, test et production, URLs et points d’entrée WSGI/ASGI.
- `apps/core/` : tableau de bord, navigation, endpoints de santé et contexte transversal.
- `apps/governance/` : comités, membres, réunions, projets, décisions, actions, documents et audit.
- `templates/` et `static/` : rendu institutionnel accessible et design tokens CSS.

## Frontières

Les vues filtrent toujours les comités via `Committee.objects.for_user(user)`. Les mutations appellent en plus `require_committee_access(..., manage=True)`. Les documents sont représentés par `DocumentReference`, indépendamment du fournisseur ; aucun couplage Paperless n’existe dans les phases 1 à 3.

## Données et exploitation

PostgreSQL est la source métier unique. Les fichiers seront déposés sur volume persistant, jamais en base. Les paramètres sensibles sont injectés par variables d’environnement. Les logs applicatifs sont structurés en JSON.

