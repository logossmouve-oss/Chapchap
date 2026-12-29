from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import UserProfile
from events.models import Event, TicketCategory

pytestmark = pytest.mark.django_db


def test_organizer_dashboard_and_category_capacity_guard():
    owner = get_user_model().objects.create_user(
        username="dashboard-owner", email="dashboard@example.com", password="unused"
    )
    UserProfile.objects.create(user=owner, is_organizer=True)
    start = timezone.now() + timedelta(days=10)
    event = Event.objects.create(
        organizer=owner, title="Dashboard event", slug="dashboard-event",
        starts_at=start, ends_at=start + timedelta(hours=2),
        status=Event.Status.DRAFT,
    )
    category = TicketCategory.objects.create(
        event=event, name="VIP", price=Decimal("15000"), capacity=10,
        reserved_count=2, sold_count=3,
    )
    client = APIClient()
    client.force_authenticate(user=owner)

    dashboard = client.get(f"/api/organizer/events/{event.id}/dashboard/")
    assert dashboard.status_code == 200
    assert dashboard.data["tickets_reserved"] == 2
    assert dashboard.data["tickets_sold"] == 3
    assert dashboard.data["tickets_available"] == 5

    response = client.patch(
        f"/api/organizer/events/{event.id}/categories/{category.id}/",
        {"capacity": 4},
        format="json",
    )
    assert response.status_code == 400


def test_public_event_detail_only_returns_published_events():
    owner = get_user_model().objects.create_user(username="public-owner")
    start = timezone.now() + timedelta(days=2)
    draft = Event.objects.create(
        organizer=owner, title="Private draft", slug="private-draft",
        starts_at=start, ends_at=start + timedelta(hours=2),
    )
    response = APIClient().get(f"/api/events/{draft.id}/")
    assert response.status_code == 404
