# Compte rendu de phase 2

## Statut

Phase 2 validée le 6 août 2026.

## Fonctionnalités terminées

- Réunions : création, recherche, filtres, modification, participants, projets liés, documents, décisions et cycle complet `planifiée → tenue → PV en préparation → PV à valider → PV validé → clôturée`.
- Procès-verbal : prévisualisation institutionnelle, soumission, retour en correction, validation, export DOCX et PDF.
- Projets et opportunités : création, fiche détaillée, modification, pays, bailleur, budget, échéance, responsable, priorité, progression, prochaine action et filtres combinés.
- Décisions : création, modification, projet lié, responsable de suivi, résultat attendu, priorité, statut, documents et création d’actions.
- Actions : création, modification des paramètres, responsables, contributeurs, échéances, priorité, progression, blocage motivé, commentaires, historique, preuves et clôture par statut.
- Documents : stockage local persistant, contrôles extension/MIME/taille, noms serveur aléatoires, autorisations de téléchargement, audit et catalogue central filtrable.
- Tableau de bord : réunions à venir et récentes, décisions ouvertes et par statut, actions à faire/en cours/bloquées/en retard/proches de l’échéance, projets par statut, échéances bailleurs et documents récents.
- Recherche : recherche globale autorisée sur réunions, projets, décisions, actions et documents.
- Exports : CSV, Excel et PDF de la liste filtrée des actions ; DOCX et PDF du procès-verbal.

## Changements techniques principaux

- Nouvelle migration `governance.0002_meeting_minutes_approved`.
- Services séparés pour les procès-verbaux et les rapports d’actions.
- Filtres serveur réutilisés par les vues et les exports afin de garantir la cohérence des résultats.
- Permissions de lecture et de gestion appliquées sur chaque nouveau parcours.
- Nouveaux écrans : détail projet, catalogue documentaire et recherche globale.
- Jeu de données remplacé par la réunion réelle du 30 juillet 2026 : 16 comptes cités, 12 participants, 4 initiatives, 5 décisions structurantes et 8 actions avec responsables et contributeurs.
- Exemples de saisie et recherches contextualisés avec programme partenaire, partenaire technique, pays prioritaire, initiative terrain, programme régional, projet A et projet B.
- Administration des comptes réservée au superadministrateur : création, modification, changement de mot de passe, activation/désactivation et suppression contrôlée.

## Vérification

- 28 tests automatisés couvrent les permissions, le scénario métier, le cycle du PV, les modifications, les documents, la recherche, les filtres, les exports, l’administration des comptes, l’historique d’avancement, l’idempotence du seed réel et la fidélité des exemples de saisie.
- Contrôles Django et migrations sans divergence.
- Export Excel inspecté, rerendu et réexporté ; aucune erreur de formule détectée.
- Export PDF rasterisé et vérifié visuellement, avec tableau, pied de page et pagination lisibles.
- Parcours vérifiés dans le navigateur à 1280 px et 390 px sans débordement horizontal.
- Image Docker reconstruite et pile PostgreSQL/Gunicorn contrôlée via l’endpoint de santé.

## Limites reportées à la phase 3

- Notifications applicatives et e-mail.
- Authentification OIDC/Keycloak et durcissement de production.
- Sauvegarde/restauration automatisée, observabilité et Kubernetes.
- Suppression logique documentaire et politiques de rétention avancées.
- Paperless-ngx reste volontairement hors périmètre jusqu’à la phase 4 optionnelle.

## Prochaine étape

Commencer la phase 3 par le modèle de notifications et les tâches planifiées, puis traiter la sécurité, les sauvegardes, l’observabilité et le déploiement Kubernetes.
