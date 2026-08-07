# Déploiement Kubernetes

Créer le secret hors dépôt :

```bash
kubectl -n governance create secret generic governance-secrets \
  --from-literal=DJANGO_SECRET_KEY='change-me' \
  --from-literal=DATABASE_URL='postgresql://user:password@postgres:5432/governance'
```

Appliquer les ressources :

```bash
kubectl apply -f namespace.yaml
kubectl apply -f configmap.yaml -f backup-pvc.yaml -f deployment.yaml -f cronjob-backup.yaml
```

L’image est volontairement un exemple : remplacez `registry.example.org/governance:3.0.0` par votre registre. Le `CronJob` exécute la même commande que l’installation locale : `python manage.py backup_database`.
