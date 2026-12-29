from django.core import signing
from django.db import transaction
from django.utils import timezone

from .models import CheckInLog, Event, EventStaff, Order, Ticket


class CheckInError(Exception):
    def __init__(self, message, code="invalid_ticket"):
        super().__init__(message)
        self.code = code


def can_manage_event(user, event):
    if not user or not user.is_authenticated:
        return False
    if user.is_staff or user.is_superuser or event.organizer_id == user.id:
        return True
    return EventStaff.objects.filter(
        event=event,
        user=user,
        is_active=True,
        role__in=[EventStaff.Role.MANAGER, EventStaff.Role.CHECKIN],
    ).exists()


@transaction.atomic
def scan_ticket(*, qr_payload, event_id, scanner):
    try:
        data = signing.loads(
            qr_payload,
            salt="chapchap.ticket.v1",
            max_age=60 * 60 * 24 * 365,
        )
    except (signing.BadSignature, signing.SignatureExpired, TypeError, ValueError) as exc:
        raise CheckInError("QR code invalide ou expiré.") from exc

    public_id = data.get("ticket") if isinstance(data, dict) else None
    if not public_id:
        raise CheckInError("QR code invalide.")

    try:
        ticket = Ticket.objects.select_for_update().select_related(
            "order_item__order", "order_item__ticket_category__event"
        ).get(public_id=public_id)
    except Ticket.DoesNotExist as exc:
        raise CheckInError("Billet introuvable.") from exc

    order = ticket.order_item.order
    event = ticket.order_item.ticket_category.event
    if event.pk != event_id:
        raise CheckInError("Ce billet appartient à un autre événement.", "wrong_event")
    if event.status != Event.Status.PUBLISHED:
        raise CheckInError("Cet événement n'accepte pas de contrôle d'accès.")
    if order.status != Order.Status.PAID:
        raise CheckInError("Ce billet n'est pas associé à une commande payée.", "unpaid")
    if ticket.status == Ticket.Status.USED:
        raise CheckInError("Billet déjà utilisé.", "already_used")
    if ticket.status != Ticket.Status.VALID:
        raise CheckInError("Billet invalidé.")

    ticket.status = Ticket.Status.USED
    ticket.checked_in_at = timezone.now()
    ticket.save(update_fields=["status", "checked_in_at"])
    CheckInLog.objects.create(ticket=ticket, event=event, scanned_by=scanner)
    return ticket
