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
- Inscription client, connexion par e-mail, authentification par jeton et révocation à la déconnexion.
- Permissions organisateur accordées explicitement depuis l'administration ; l'inscription publique ne peut pas s'attribuer ce rôle.
- Limitation des tentatives d'inscription et de connexion.
- Événements, catégories de billets, commandes et lignes de commande.
- Réservation temporaire avec verrouillage de la catégorie et libération idempotente à expiration.
- API publique de consultation des événements et de création de réservation.
- Tests automatisés et workflow CI.

Les paiements réels, les reversements et l'émission définitive des billets ne sont pas encore activés. Une réservation en attente n'est pas une vente payée et ne donne pas droit à un billet.

## API comptes

- `POST /api/auth/register/` : inscription client avec `email`, `password`, et facultativement `first_name` / `last_name`.
- `POST /api/auth/login/` : connexion avec `email` et `password`.
- `GET /api/auth/me/` : profil du compte connecté.
- `POST /api/auth/logout/` : révocation du jeton du compte.

Pour les routes authentifiées, envoyer l'en-tête `Authorization: Token <token>`.

Un compte nouvellement inscrit a le rôle `customer`. Un administrateur doit valider et activer son profil organisateur dans Django Admin avant l'accès à `/api/organizer/`. Les rôles ne sont jamais acceptés depuis le formulaire public d'inscription.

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

L'API publique est disponible sur `/api/events/` et `/api/reservations/`. Le contrôle de santé est disponible sur `/health/`.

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

La CI GitHub exécute également les migrations sur PostgreSQL 16.

## Politique de réutilisation

Les candidats open source sont évalués avant intégration. Eventyay Check-In est une piste pour le scanner et le mode hors ligne ; aucun code externe n'est encore copié dans ce dépôt. Les licences, les dépendances, les tests et les limites de sécurité sont consignés avant toute reprise.
