# DecisionHub — open source

![Licence MIT](https://img.shields.io/badge/licence-MIT-2f7a75.svg)
![Django](https://img.shields.io/badge/Django-5.x-0b3c5d.svg)
![Python](https://img.shields.io/badge/Python-3.12+-3776ab.svg)

Une application Django claire et extensible pour piloter une organisation de travail : réunions, projets, décisions, actions, documents et procès-verbaux. Cette copie est autonome, sans données ni marque liées à une organisation particulière.

![Écran de connexion](docs/screenshots/login.png)

## Pourquoi ce projet ?

Le produit transforme les échanges en un suivi concret : une réunion produit des décisions, chaque décision peut porter des actions, et chaque action conserve son responsable, son échéance, son avancement et son historique.

![Tableau de bord](docs/screenshots/dashboard.png)

## Fonctionnalités

- tableau de bord avec priorités, échéances, actions en retard et éléments bloqués ;
- gestion des comités et des membres ;
- réunions avec participants, ordre du jour, résumé et PV ;
- import d’un PV `.docx` ou `.pdf`, prévisualisation et confirmation avant création ;
- édition contrôlée du PV et historique des révisions ;
- projets avec budget, responsable, statut, progression et prochaine action ;
- décisions reliées à une réunion et à un projet ;
- actions assignées, contributeurs, échéance, statut, progression et commentaires ;
- documents associés à une réunion, un projet, une décision ou une action ;
- exports PDF, DOCX et tableurs ;
- administration des comptes et journal d’audit ;
- interface responsive en français, utilisable au clavier.

## Parcours principal

```mermaid
flowchart LR
  A[Réunion] --> B[Décision]
  B --> C[Action]
  C --> D[Avancement]
  C --> E[Historique]
  A --> F[PV éditable]
  F --> G[Export PDF / DOCX]
  H[PV existant] --> I[Import + prévisualisation]
  I --> A
```

## Démarrage local

```bash
python -m venv .venv
# Windows
.venv\\Scripts\\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Ouvrir ensuite <http://localhost:8000>.

Pour tester cette copie à côté d’une autre instance :

```bash
python manage.py runserver 0.0.0.0:8001
```

## Jeu de démonstration

Le seed génère un comité, des utilisateurs, une réunion, des projets, des décisions et des actions neutres. Les valeurs sont destinées à être remplacées par vos propres données.

| Compte | Identifiant | Mot de passe |
| --- | --- | --- |
| Administrateur | `admin@example.org` | `OpenSource-Demo-2026!` |
| Utilisateur | `alex.martin` | `OpenSource-Demo-2026!` |

Ces identifiants sont uniquement destinés au développement local. Changez-les avant tout déploiement réel.

## Importer un PV

1. Ouvrir **Réunions → Importer un PV**.
2. Choisir un fichier `.docx` ou `.pdf`.
3. Vérifier le titre, les participants et les actions détectées.
4. Corriger les champs si nécessaire.
5. Confirmer : la réunion, les décisions et les actions sont alors créées.

Aucune donnée n’est créée avant la confirmation finale.

## Architecture

```text
pv/
├── apps/governance/       # modèles, vues, formulaires, services et tests
├── config/                # configuration Django
├── templates/             # interface serveur
├── static/                # CSS et assets
├── docs/                  # documentation et captures
├── requirements/          # dépendances par environnement
└── manage.py
```

Le projet utilise Django côté serveur, SQLite pour le démarrage rapide et PostgreSQL en production. Les fichiers déposés restent dans le stockage configuré par Django.

## Configuration

Copier `.env.example` vers `.env`, puis adapter notamment :

- `DJANGO_SECRET_KEY` ;
- `DJANGO_DEBUG` ;
- `DJANGO_ALLOWED_HOSTS` ;
- `DATABASE_URL` ;
- `APP_MAX_UPLOAD_SIZE` ;
- les paramètres de stockage documentaire.

## Qualité et tests

```bash
python manage.py check
python manage.py test
```

## Licence

Distribué sous licence [MIT](LICENSE). Les contributions, adaptations et réutilisations sont bienvenues.
