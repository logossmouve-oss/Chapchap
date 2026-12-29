# Chapchap

Plateforme de billetterie et de gestion d'événements, conçue pour le Gabon et extensible à l'Afrique centrale.

## Principes

- Réutiliser les composants open source après vérification de leur licence, de leur sécurité et de leur adéquation.
- Développer les composants métier manquants ou non réutilisables.
- Ne jamais confirmer une vente ni émettre un billet sur la seule base d'une notification de paiement non vérifiée.
- Garder les quotas et les réservations cohérents sous concurrence.
- Aucun fournisseur payant n'est une dépendance obligatoire du développement local.

## Socle actuel

- Django 5.2 + Django REST Framework.
- PostgreSQL en environnement Docker ; SQLite est disponible pour le développement local.
- Événements, catégories de billets, commandes et lignes de commande.
- Réservation temporaire avec verrouillage de la catégorie et libération idempotente à expiration.
- API publique de consultation des événements et de création de réservation.
- Tests automatisés et workflow CI.

Les paiements réels, les reversements et l'émission définitive des billets ne sont pas encore activés. Une réservation en attente n'est pas une vente payée et ne donne pas droit à un billet.

## Démarrage local

Python 3.12+ :

```powershell
py -3.12 -m venv .venv
.venv\\Scripts\\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
python manage.py migrate
python manage.py runserver
```

L'API est disponible sur /api/events/, /api/reservations/ et le contrôle de santé sur /health/.

## Démarrage Docker

```bash
docker compose up --build
```

Le compte et le mot de passe PostgreSQL du compose sont réservés au développement local. Ils ne doivent jamais être utilisés en production.

## Vérifications

```bash
ruff check .
python manage.py check
python manage.py makemigrations --check --dry-run
pytest
```

## Politique de réutilisation

Les candidats open source sont évalués avant intégration. Eventyay Check-In est une piste pour le scanner et le mode hors ligne ; aucun code externe n'est encore copié dans ce dépôt. Les licences, les dépendances, les tests et les limites de sécurité sont consignés avant toute reprise.
