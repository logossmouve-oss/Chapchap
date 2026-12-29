from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import (
    Order,
    OrderItem,
    PaymentAttempt,
    PaymentWebhookEvent,
    Ticket,
    TicketCategory,
)


class PaymentSettlementError(Exception):
    pass


@transaction.atomic
def create_payment_attempt(*, order_reference, buyer, provider):
    order = Order.objects.select_for_update().get(
        reference=order_reference, buyer=buyer
    )
    if order.status != Order.Status.PENDING:
        raise PaymentSettlementError("Cette commande n'est plus payable.")
    if order.expires_at <= timezone.now():
        raise PaymentSettlementError("La réservation a expiré.")
    if not provider or len(provider) > 40:
        raise PaymentSettlementError("Fournisseur de paiement invalide.")
    return PaymentAttempt.objects.create(
        order=order,
        provider=provider,
        amount=order.total_amount,
        currency=order.currency,
        status=PaymentAttempt.Status.CREATED,
    )


@transaction.atomic
def confirm_verified_payment(
    *,
    payment_attempt_id,
    provider_event_id,
    payload_digest,
    provider_reference="",
    received_amount,
    received_currency,
):
    """Call only after a provider adapter has cryptographically verified its webhook."""
    attempt = PaymentAttempt.objects.select_for_update().select_related("order").get(
        pk=payment_attempt_id
    )
    order = Order.objects.select_for_update().get(pk=attempt.order_id)

    if attempt.status == PaymentAttempt.Status.SUCCEEDED and order.status == Order.Status.PAID:
        return order

    if (
        order.status != Order.Status.PENDING
        or order.expires_at <= timezone.now()
        or order.event.status != order.event.Status.PUBLISHED
    ):
        raise PaymentSettlementError(
            "Paiement tardif : rapprochement manuel requis avant émission du billet."
        )
    if Decimal(str(received_amount)) != attempt.amount:
        raise PaymentSettlementError("Le montant reçu ne correspond pas à la commande.")
    if str(received_currency).upper() != attempt.currency:
        raise PaymentSettlementError("La devise reçue ne correspond pas à la commande.")
    if attempt.amount != order.total_amount or attempt.currency != order.currency:
        raise PaymentSettlementError("La tentative de paiement ne correspond plus à la commande.")

    try:
        with transaction.atomic():
            PaymentWebhookEvent.objects.create(
                provider=attempt.provider,
                event_id=provider_event_id,
                payload_digest=payload_digest,
            )
    except IntegrityError as exc:
        existing = PaymentWebhookEvent.objects.get(
            provider=attempt.provider, event_id=provider_event_id
        )
        if existing.payload_digest != payload_digest:
            raise PaymentSettlementError("Identifiant de notification réutilisé avec un contenu différent.") from exc
        if order.status == Order.Status.PAID:
            return order
        raise PaymentSettlementError("Notification déjà traitée.") from exc

    items = list(OrderItem.objects.filter(order=order).select_related("ticket_category"))
    if not items:
        raise PaymentSettlementError("Commande sans ligne de billet.")

    for item in items:
        category = TicketCategory.objects.select_for_update().get(pk=item.ticket_category_id)
        if category.reserved_count < item.quantity:
            raise PaymentSettlementError("Réservation de stock incohérente.")
        category.reserved_count -= item.quantity
        category.sold_count += item.quantity
        category.save(update_fields=["reserved_count", "sold_count"])
        Ticket.objects.bulk_create(
            [Ticket(order_item=item) for _ in range(item.quantity)]
        )

    attempt.status = PaymentAttempt.Status.SUCCEEDED
    attempt.provider_reference = provider_reference
    attempt.save(update_fields=["status", "provider_reference", "updated_at"])
    order.status = Order.Status.PAID
    order.save(update_fields=["status", "updated_at"])
    return order
