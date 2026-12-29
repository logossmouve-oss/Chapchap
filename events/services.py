from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import Event, Order, OrderItem, TicketCategory

RESERVATION_TTL_MINUTES = 15


class ReservationError(Exception):
    """Expected business-rule failure while reserving ticket inventory."""


@transaction.atomic
def reserve_tickets(*, event_id: int, category_id: int, quantity: int, buyer_email: str, buyer=None) -> Order:
    if isinstance(quantity, bool) or quantity < 1 or quantity > 10:
        raise ReservationError("La quantité doit être comprise entre 1 et 10.")
    if not buyer_email or "@" not in buyer_email:
        raise ReservationError("Une adresse e-mail valide est obligatoire.")

    event = Event.objects.get(pk=event_id, status=Event.Status.PUBLISHED)
    category = TicketCategory.objects.select_for_update().get(
        pk=category_id, event=event, is_active=True
    )
    if category.available < quantity:
        raise ReservationError("Le nombre de billets demandé n'est plus disponible.")

    category.reserved_count += quantity
    category.save(update_fields=["reserved_count"])

    line_total = (category.price * quantity).quantize(Decimal("0.01"))
    order = Order.objects.create(
        event=event,
        buyer_email=buyer_email.lower().strip(),
        buyer=buyer,
        currency=event.currency,
        total_amount=line_total,
        expires_at=timezone.now() + timedelta(minutes=RESERVATION_TTL_MINUTES),
    )
    OrderItem.objects.create(
        order=order,
        ticket_category=category,
        quantity=quantity,
        unit_price=category.price,
        line_total=line_total,
    )
    return order


@transaction.atomic
def expire_reservation(*, order_id: int) -> bool:
    order = Order.objects.select_for_update().get(pk=order_id)
    if order.status != Order.Status.PENDING or order.expires_at > timezone.now():
        return False

    item = order.items.select_related("ticket_category").get()
    category = TicketCategory.objects.select_for_update().get(pk=item.ticket_category_id)
    category.reserved_count -= item.quantity
    category.save(update_fields=["reserved_count"])
    order.status = Order.Status.EXPIRED
    order.save(update_fields=["status", "updated_at"])
    return True


@transaction.atomic
def cancel_reservation(*, order_id: int, buyer) -> bool:
    order = Order.objects.select_for_update().get(pk=order_id, buyer=buyer)
    if order.status != Order.Status.PENDING:
        return False
    if order.payment_attempts.filter(
        status__in=["created", "pending"]
    ).exists():
        raise ReservationError("Un paiement est en cours ; attendez sa confirmation ou son échec.")
    item = order.items.get()
    category = TicketCategory.objects.select_for_update().get(pk=item.ticket_category_id)
    if category.reserved_count < item.quantity:
        raise ReservationError("Stock réservé incohérent ; intervention nécessaire.")
    category.reserved_count -= item.quantity
    category.save(update_fields=["reserved_count"])
    order.status = Order.Status.CANCELLED
    order.save(update_fields=["status", "updated_at"])
    return True
