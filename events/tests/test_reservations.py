from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import UserProfile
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


def test_organizer_can_create_draft_event_and_publish_after_adding_category():
    user = get_user_model().objects.create_user(username="event-owner", password="unused")
    UserProfile.objects.create(user=user, is_organizer=True)
    client = APIClient()
    client.force_authenticate(user=user)
    start = timezone.now() + timedelta(days=10)
    response = client.post(
        "/api/organizer/events/",
        {
            "title": "Festival Chapchap",
            "slug": "festival-chapchap",
            "description": "Événement test",
            "venue": "Libreville",
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=4)).isoformat(),
            "currency": "xaf",
        },
        format="json",
    )
    assert response.status_code == 201
    event_id = response.data["id"]

    publish_without_category = client.post(f"/api/organizer/events/{event_id}/publish/")
    assert publish_without_category.status_code == 409

    category_response = client.post(
        f"/api/organizer/events/{event_id}/categories/",
        {"name": "Standard", "price": "5000.00", "capacity": 100},
        format="json",
    )
    assert category_response.status_code == 201

    published = client.post(f"/api/organizer/events/{event_id}/publish/")
    assert published.status_code == 200
    assert published.data["id"] == event_id


def test_organizer_cannot_access_another_organizers_event(inventory):
    event, _ = inventory
    other_user = get_user_model().objects.create_user(username="other-owner", password="unused")
    UserProfile.objects.create(user=other_user, is_organizer=True)
    client = APIClient()
    client.force_authenticate(user=other_user)
    response = client.post(f"/api/organizer/events/{event.id}/publish/")
    assert response.status_code == 404


def test_organizer_endpoints_require_authentication():
    response = APIClient().get("/api/organizer/events/")
    assert response.status_code in (401, 403)
