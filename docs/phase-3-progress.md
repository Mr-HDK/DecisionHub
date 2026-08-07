# Compte rendu de phase 3 — lot 1

## Statut

Le premier lot de la phase 3 est opérationnel : notifications internes et rappels planifiés.

## Livré

- modèle `Notification` avec type, destinataire, message, lien, lecture et date ;
- commande `python manage.py generate_notifications` ;
- rappels pour les actions arrivant à échéance ou en retard ;
- rappels pour les réunions des sept prochains jours ;
- rappel lorsqu’un PV est en attente de validation ;
- centre de notifications dans l’interface avec badge non lu et marquage global comme lu ;
- migration `governance.0005_notification` ;
- tests de régression phase 2 et contrôles Django validés.

## Utilisation en planification

Exécuter la commande périodiquement avec le planificateur de votre environnement :

```bash
python manage.py generate_notifications
```

Sur Linux, elle peut être appelée par cron ; sur Kubernetes, par un `CronJob`. L’envoi e-mail et l’authentification OIDC restent les prochains lots de la phase 3.
