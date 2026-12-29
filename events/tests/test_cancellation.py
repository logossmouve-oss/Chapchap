from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from events.models import Event, Order, TicketCategory
from events.services import cancel_reservation, reserve_tickets

pytestmark = pytest.mark.django_db


def test_buyer_can_cancel_pending_reservation_and_release_stock():
    buyer = get_user_model().objects.create_user(
        username="buyer", email="buyer@example.com", password="unused"
    )
    event = Event.objects.create(
        organizer=buyer, title="Cancel test", slug="cancel-test",
        starts_at=timezone.now() + timedelta(days=2),
        ends_at=timezone.now() + timedelta(days=2, hours=2),
        status=Event.Status.PUBLISHED,
    )
    category = TicketCategory.objects.create(
        event=event, name="Standard", price=Decimal("3000"), capacity=4
    )
    order = reserve_tickets(
        event_id=event.id, category_id=category.id, quantity=2,
        buyer_email=buyer.email, buyer=buyer,
    )
    assert cancel_reservation(order_id=order.id, buyer=buyer) is True
    assert cancel_reservation(order_id=order.id, buyer=buyer) is False
    order.refresh_from_db()
    category.refresh_from_db()
    assert order.status == Order.Status.CANCELLED
    assert category.reserved_count == 0
    assert category.available == 4


def test_another_customer_cannot_cancel_order():
    buyer = get_user_model().objects.create_user(
        username="buyer2", email="buyer2@example.com", password="unused"
    )
    stranger = get_user_model().objects.create_user(
        username="stranger", email="stranger@example.com", password="unused"
    )
    event = Event.objects.create(
        organizer=buyer, title="Ownership test", slug="ownership-test",
        starts_at=timezone.now() + timedelta(days=2),
        ends_at=timezone.now() + timedelta(days=2, hours=2),
        status=Event.Status.PUBLISHED,
    )
    category = TicketCategory.objects.create(
        event=event, name="Standard", price=Decimal("3000"), capacity=4
    )
    order = reserve_tickets(
        event_id=event.id, category_id=category.id, quantity=1,
        buyer_email=buyer.email, buyer=buyer,
    )
    with pytest.raises(Order.DoesNotExist):
        cancel_reservation(order_id=order.id, buyer=stranger)
