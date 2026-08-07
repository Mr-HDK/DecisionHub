# Plan d’implémentation

## Phase 1 — validée le 5 août 2026

1. Socle Django, paramètres, PostgreSQL et Docker Compose.
2. Modèle métier complet et migrations.
3. Contrôle d’accès inter-comités et journal d’audit.
4. Design system, connexion, accueil, liste et fiche comité, membres.
5. Tests unitaires, permissions, santé et responsive visuel.

## Phase 2 — validée le 6 août 2026

1. Parcours complets réunions → décisions → actions, avec modification et historique.
2. Participants, documents locaux contextuels et catalogue documentaire central.
3. Cycle de rédaction, soumission, validation et clôture du procès-verbal.
4. Exports CSV, Excel et PDF des actions ; exports DOCX/PDF du PV.
5. Recherche globale, filtres combinés et tableau de bord métier complet.
6. Tests de permissions et scénario end-to-end, contrôles responsive et validation Docker.

## Phases suivantes

- Phase 3 : notifications, durcissement, sauvegarde, observabilité et Kubernetes.
- Phase 4 optionnelle : fournisseur Paperless-ngx par API officielle après validation des phases précédentes.
