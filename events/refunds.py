from django.db import transaction
from django.utils import timezone

from .models import Order, OrderItem, RefundRequest, Ticket, TicketCategory


class RefundError(Exception):
    pass


@transaction.atomic
def request_refund(*, order_id, buyer, reason):
    order = Order.objects.select_for_update().get(pk=order_id, buyer=buyer)
    if order.status != Order.Status.PAID:
        raise RefundError("Seule une commande payée peut faire l'objet d'une demande.")
    if not reason or not reason.strip():
        raise RefundError("Le motif du remboursement est obligatoire.")
    refund, created = RefundRequest.objects.get_or_create(
        order=order, defaults={"reason": reason.strip()}
    )
    if not created:
        raise RefundError("Une demande de remboursement existe déjà.")
    order.status = Order.Status.REFUND_PENDING
    order.save(update_fields=["status", "updated_at"])
    return refund


@transaction.atomic
def review_refund(*, refund_id, reviewer, approve):
    refund = RefundRequest.objects.select_for_update().select_related("order__event").get(
        pk=refund_id
    )
    order = Order.objects.select_for_update().get(pk=refund.order_id)
    if order.event.organizer_id != reviewer.id and not reviewer.is_staff:
        raise RefundError("Vous ne pouvez pas examiner cette demande.")
    if refund.status != RefundRequest.Status.REQUESTED:
        raise RefundError("Cette demande a déjà été examinée.")
    refund.status = (
        RefundRequest.Status.APPROVED if approve else RefundRequest.Status.REJECTED
    )
    refund.reviewed_at = timezone.now()
    refund.reviewed_by = reviewer
    refund.save(update_fields=["status", "reviewed_at", "reviewed_by"])
    if not approve:
        order.status = Order.Status.PAID
        order.save(update_fields=["status", "updated_at"])
    return refund


@transaction.atomic
def mark_refund_completed(*, refund_id):
    """Internal callback after the payment provider confirms the money was returned."""
    refund = RefundRequest.objects.select_for_update().select_related("order").get(pk=refund_id)
    order = Order.objects.select_for_update().get(pk=refund.order_id)
    if refund.status != RefundRequest.Status.APPROVED:
        raise RefundError("Le remboursement doit être approuvé avant confirmation.")
    if order.status != Order.Status.REFUND_PENDING:
        raise RefundError("État de commande incompatible avec le remboursement.")
    items = list(OrderItem.objects.filter(order=order))
    for item in items:
        category = TicketCategory.objects.select_for_update().get(pk=item.ticket_category_id)
        if category.sold_count < item.quantity:
            raise RefundError("Stock vendu incohérent ; intervention nécessaire.")
        category.sold_count -= item.quantity
        category.save(update_fields=["sold_count"])
    Ticket.objects.filter(order_item__order=order).update(status=Ticket.Status.VOID)
    refund.status = RefundRequest.Status.COMPLETED
    refund.save(update_fields=["status"])
    order.status = Order.Status.REFUNDED
    order.save(update_fields=["status", "updated_at"])
    return refund
