# Hypothèses de travail

- Le dépôt était vide au démarrage le 5 août 2026.
- La phase 1 est la seule phase autorisée pour ce premier incrément ; Paperless-ngx reste hors périmètre.
- L’interface est en français et le fuseau métier par défaut est `Africa/Tunis`, siège de l’OPEN SOURCE.
- PostgreSQL est obligatoire sous Docker et en production. SQLite en mémoire est accepté uniquement pour les tests rapides.
- Le compte Django local sert au développement. La future intégration OIDC sera isolée dans la couche d’authentification sans modifier les modèles métier.
- Le rôle « administrateur de la plateforme » dans un comité ne remplace pas le drapeau Django `is_superuser` pour les opérations globales.
- Les écrans des réunions, projets, décisions, actions et documents sont annoncés mais volontairement non actifs jusqu’à la phase 2.
- Un CSS compilé sans dépendance frontend est utilisé en phase 1 pour rendre le socle immédiatement exploitable. L’adoption éventuelle d’une chaîne Tailwind sera réévaluée sans changer les tokens.

