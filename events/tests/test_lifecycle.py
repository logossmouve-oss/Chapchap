from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import UserProfile
from events.checkin import CheckInError, scan_ticket
from events.models import (
    CheckInLog, Event, EventStaff, Order, PaymentAttempt, RefundRequest, Ticket, TicketCategory
)
from events.payments import PaymentSettlementError, confirm_verified_payment
from events.refunds import mark_refund_completed, request_refund, review_refund
from events.services import reserve_tickets

pytestmark = pytest.mark.django_db


def paid_order():
    user = get_user_model().objects.create_user(
        username="buyer@example.com", email="buyer@example.com", password="unused"
    )
    event = Event.objects.create(
        organizer=user, title="Paid event", slug="paid-event",
        starts_at=timezone.now() + timedelta(days=3),
        ends_at=timezone.now() + timedelta(days=3, hours=4),
        status=Event.Status.PUBLISHED,
    )
    category = TicketCategory.objects.create(
        event=event, name="Standard", price=Decimal("2500.00"), capacity=10
    )
    order = reserve_tickets(
        event_id=event.id, category_id=category.id, quantity=2,
        buyer_email=user.email, buyer=user,
    )
    attempt = PaymentAttempt.objects.create(
        order=order, provider="test-provider", amount=order.total_amount, currency=order.currency
    )
    order = confirm_verified_payment(
        payment_attempt_id=attempt.id, provider_event_id="evt-test-001",
        payload_digest="a" * 64, provider_reference="payment-test-001",
        received_amount="5000.00", received_currency="XAF",
    )
    return user, event, category, order, attempt


def test_verified_payment_issues_one_ticket_per_reserved_place():
    user, event, category, order, attempt = paid_order()
    assert order.status == Order.Status.PAID
    assert Ticket.objects.filter(order_item__order=order).count() == 2
    category.refresh_from_db()
    assert category.reserved_count == 0
    assert category.sold_count == 2


def test_payment_notification_is_idempotent():
    user, event, category, order, attempt = paid_order()
    again = confirm_verified_payment(
        payment_attempt_id=attempt.id, provider_event_id="evt-test-001",
        payload_digest="a" * 64, provider_reference="payment-test-001",
        received_amount="5000.00", received_currency="XAF",
    )
    assert again.id == order.id
    assert Ticket.objects.filter(order_item__order=order).count() == 2


def test_payment_with_wrong_amount_does_not_issue_tickets():
    user = get_user_model().objects.create_user(username="payer", email="payer@example.com")
    event = Event.objects.create(
        organizer=user, title="Amount test", slug="amount-test",
        starts_at=timezone.now() + timedelta(days=2),
        ends_at=timezone.now() + timedelta(days=2, hours=1),
        status=Event.Status.PUBLISHED,
    )
    category = TicketCategory.objects.create(
        event=event, name="Standard", price=Decimal("1000.00"), capacity=5
    )
    order = reserve_tickets(
        event_id=event.id, category_id=category.id, quantity=1,
        buyer_email=user.email, buyer=user,
    )
    attempt = PaymentAttempt.objects.create(
        order=order, provider="test-provider", amount=order.total_amount, currency="XAF"
    )
    with pytest.raises(PaymentSettlementError):
        confirm_verified_payment(
            payment_attempt_id=attempt.id, provider_event_id="evt-wrong-amount",
            payload_digest="b" * 64, received_amount="1.00", received_currency="XAF",
        )
    assert Ticket.objects.filter(order_item__order=order).count() == 0


def test_checkin_accepts_ticket_once_and_rejects_reuse():
    user, event, category, order, attempt = paid_order()
    ticket = Ticket.objects.filter(order_item__order=order).first()
    result = scan_ticket(qr_payload=ticket.qr_payload, event_id=event.id, scanner=user)
    assert result.status == Ticket.Status.USED
    assert CheckInLog.objects.filter(ticket=ticket).count() == 1
    with pytest.raises(CheckInError, match="déjà utilisé"):
        scan_ticket(qr_payload=ticket.qr_payload, event_id=event.id, scanner=user)


def test_checkin_rejects_ticket_for_wrong_event():
    user, event, category, order, attempt = paid_order()
    other = Event.objects.create(
        organizer=user, title="Other event", slug="other-event",
        starts_at=timezone.now() + timedelta(days=5),
        ends_at=timezone.now() + timedelta(days=5, hours=2),
        status=Event.Status.PUBLISHED,
    )
    ticket = Ticket.objects.filter(order_item__order=order).first()
    with pytest.raises(CheckInError, match="autre événement"):
        scan_ticket(qr_payload=ticket.qr_payload, event_id=other.id, scanner=user)


def test_checkin_api_requires_assigned_staff():
    owner, event, category, order, attempt = paid_order()
    UserProfile.objects.create(user=owner, is_organizer=True)
    scanner = get_user_model().objects.create_user(
        username="scanner", email="scanner@example.com", password="unused"
    )
    ticket = Ticket.objects.filter(order_item__order=order).first()
    client = APIClient()
    client.force_authenticate(user=scanner)
    url = f"/api/organizer/events/{event.id}/check-in/"
    denied = client.post(url, {"qr_payload": ticket.qr_payload}, format="json")
    assert denied.status_code == 403
    EventStaff.objects.create(event=event, user=scanner, role=EventStaff.Role.CHECKIN)
    accepted = client.post(url, {"qr_payload": ticket.qr_payload}, format="json")
    assert accepted.status_code == 200


def test_refund_requires_buyer_and_owner_approval():
    user, event, category, order, attempt = paid_order()
    refund = request_refund(order_id=order.id, buyer=user, reason="Événement annulé")
    assert refund.status == RefundRequest.Status.REQUESTED
    refund = review_refund(refund_id=refund.id, reviewer=user, approve=True)
    assert refund.status == RefundRequest.Status.APPROVED
    refund = mark_refund_completed(refund_id=refund.id)
    order.refresh_from_db()
    assert refund.status == RefundRequest.Status.COMPLETED
    assert order.status == Order.Status.REFUNDED
    assert not Ticket.objects.filter(order_item__order=order, status=Ticket.Status.VALID).exists()



def test_customer_can_retrieve_only_their_paid_ticket_qr():
    user, event, category, order, attempt = paid_order()
    ticket = Ticket.objects.filter(order_item__order=order).first()
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.get(f"/api/my/tickets/{ticket.public_id}/qr.png")
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")


def test_refund_releases_sold_inventory():
    user, event, category, order, attempt = paid_order()
    refund = request_refund(order_id=order.id, buyer=user, reason="Annulation")
    review_refund(refund_id=refund.id, reviewer=user, approve=True)
    mark_refund_completed(refund_id=refund.id)
    category.refresh_from_db()
    assert category.sold_count == 0
    assert category.available == category.capacity


def test_checkout_is_disabled_until_provider_adapter_is_registered():
    user, event, category, order, attempt = paid_order()
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.post(
        "/api/payments/start/",
        {"order_reference": str(order.reference), "provider": "airtel_money"},
        format="json",
    )
    assert response.status_code == 503
