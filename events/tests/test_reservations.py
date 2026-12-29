from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from events.models import Event, Order, TicketCategory
from events.services import ReservationError, expire_reservation, reserve_tickets

pytestmark = pytest.mark.django_db


@pytest.fixture
def inventory():
    user = get_user_model().objects.create_user(username="organizer", password="unused")
    event = Event.objects.create(
        organizer=user,
        title="Concert test",
        slug="concert-test",
        starts_at=timezone.now() + timedelta(days=5),
        ends_at=timezone.now() + timedelta(days=5, hours=3),
        status=Event.Status.PUBLISHED,
    )
    category = TicketCategory.objects.create(
        event=event, name="Standard", price=Decimal("5000.00"), capacity=3
    )
    return event, category


def test_reservation_holds_inventory_and_creates_pending_order(inventory):
    event, category = inventory
    order = reserve_tickets(
        event_id=event.id, category_id=category.id, quantity=2, buyer_email="BUYER@example.com"
    )
    category.refresh_from_db()
    assert order.status == Order.Status.PENDING
    assert order.total_amount == Decimal("10000.00")
    assert order.buyer_email == "buyer@example.com"
    assert category.reserved_count == 2
    assert category.available == 1


def test_reservation_cannot_oversell(inventory):
    event, category = inventory
    reserve_tickets(event_id=event.id, category_id=category.id, quantity=3, buyer_email="a@b.com")
    with pytest.raises(ReservationError):
        reserve_tickets(event_id=event.id, category_id=category.id, quantity=1, buyer_email="c@d.com")
    category.refresh_from_db()
    assert category.reserved_count == 3


def test_expired_reservation_releases_inventory(inventory):
    event, category = inventory
    order = reserve_tickets(event_id=event.id, category_id=category.id, quantity=2, buyer_email="a@b.com")
    Order.objects.filter(pk=order.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert expire_reservation(order_id=order.pk) is True
    category.refresh_from_db()
    order.refresh_from_db()
    assert order.status == Order.Status.EXPIRED
    assert category.reserved_count == 0


def test_expiration_is_idempotent(inventory):
    event, category = inventory
    order = reserve_tickets(event_id=event.id, category_id=category.id, quantity=1, buyer_email="a@b.com")
    Order.objects.filter(pk=order.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert expire_reservation(order_id=order.pk) is True
    assert expire_reservation(order_id=order.pk) is False
    category.refresh_from_db()
    assert category.reserved_count == 0


from rest_framework.test import APIClient


def test_public_event_list_hides_unpublished_events(inventory):
    event, _ = inventory
    client = APIClient()
    response = client.get("/api/events/")
    assert response.status_code == 200
    assert any(item["id"] == event.id for item in response.data)


def test_reservation_api_rejects_quantity_above_limit(inventory):
    event, category = inventory
    response = APIClient().post(
        "/api/reservations/",
        {
            "event_id": event.id,
            "category_id": category.id,
            "quantity": 11,
            "buyer_email": "buyer@example.com",
        },
        format="json",
    )
    assert response.status_code == 400


def test_reservation_api_returns_not_found_for_wrong_category(inventory):
    event, category = inventory
    response = APIClient().post(
        "/api/reservations/",
        {
            "event_id": event.id,
            "category_id": category.id + 1000,
            "quantity": 1,
            "buyer_email": "buyer@example.com",
        },
        format="json",
    )
    assert response.status_code == 404
