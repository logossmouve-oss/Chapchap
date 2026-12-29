# Chapchap

Plateforme de billetterie et de gestion d'événements, conçue pour le Gabon et extensible à l'Afrique centrale.

## Socle applicatif

- Django 5.2, Django REST Framework et PostgreSQL.
- Comptes clients, connexion par e-mail, jetons d'accès et déconnexion.
- Rôle organisateur accordé explicitement par un administrateur.
- Création, publication et gestion des événements et catégories de billets.
- Affectation d'agents à un événement avec rôle de contrôle d'accès.
- Réservation temporaire, annulation client et expiration automatique via commande.
- Commandes liées aux comptes clients et historique personnel.
- Contrat d'intégration des fournisseurs de paiement.
- Confirmation interne d'un paiement vérifié, idempotence des notifications, contrôle montant/devise et émission des billets.
- QR de billet signé, contrôle d'accès en ligne et journal des scans.
- Demandes de remboursement, examen organisateur et finalisation interne après confirmation du prestataire.
- Tests automatisés et CI sur PostgreSQL 16.

## API principale

| Fonction | Route |
|---|---|
| Événements publiés | `GET /api/events/` |
| Réserver | `POST /api/reservations/` |
| Inscription | `POST /api/auth/register/` |
| Connexion | `POST /api/auth/login/` |
| Profil | `GET /api/auth/me/` |
| Déconnexion | `POST /api/auth/logout/` |
| Mes commandes | `GET /api/my/orders/` |
| Annuler une réservation | `POST /api/my/orders/{id}/cancel/` |
| Mes billets | `GET /api/my/tickets/` |
| Démarrer un paiement | `POST /api/payments/start/` |
| Webhook fournisseur | `POST /api/payments/webhooks/{provider}/` |
| Demander un remboursement | `POST /api/orders/{id}/refund/` |
| Événements organisateur | `GET/POST /api/organizer/events/` |
| Catégories | `POST /api/organizer/events/{id}/categories/` |
| Publier | `POST /api/organizer/events/{id}/publish/` |
| Agents | `GET/POST /api/organizer/events/{id}/staff/` |
| Retirer un agent | `DELETE /api/organizer/events/{id}/staff/{staff_id}/` |
| Scanner un billet | `POST /api/organizer/events/{id}/check-in/` |
| Remboursements organisateur | `GET/POST /api/organizer/events/{id}/refunds/` |

Pour les routes authentifiées, utiliser `Authorization: Token <token>`.

## Limites explicites à ce stade

- Aucun fournisseur de paiement réel n'est encore enregistré. La route de démarrage renvoie donc une indisponibilité tant qu'un adaptateur fournisseur n'est pas configuré.
- Le webhook ne traite un paiement que si l'adaptateur fournisseur vérifie cryptographiquement la signature et renvoie un événement normalisé. Aucun endpoint public ne permet de déclarer soi-même une commande payée.
- Les remboursements sont enregistrés et examinés dans Chapchap ; le statut « effectué » doit être appelé uniquement après confirmation effective du prestataire.
- Le contrôle d'accès est actuellement en ligne. Le scan hors ligne multi-appareils nécessite une stratégie de synchronisation et de résolution des doublons ; il n'est pas présenté comme disponible.
- Les billets payés sont consultables par le compte client qui a effectué la réservation authentifiée. Les réservations invitées ne sont pas encore dotées d'un mécanisme sécurisé de récupération par e-mail.
- Pas encore de frontend public complet, d'application scanner PWA, de génération PDF, de notifications e-mail/SMS ni de reversement organisateur.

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

Docker :

```bash
docker compose up --build
```

## Tâche périodique

Libérer les réservations expirées :

```bash
python manage.py expire_reservations --limit 500
```

Planifier cette commande avec le planificateur de tâches du serveur. Elle est idempotente pour les commandes déjà expirées.

## Vérifications

```bash
ruff check .
python manage.py check
python manage.py makemigrations --check --dry-run
pytest
```

## Réutilisation open source

Les composants Eventyay/Hi.Events/pretix restent en cours d'évaluation. Aucun code externe n'est encore copié dans ce dépôt. La reprise d'un scanner, d'un frontend ou d'un moteur de billetterie sera décidée après la revue complète des licences, dépendances, architecture et sécurité avec Codex.
