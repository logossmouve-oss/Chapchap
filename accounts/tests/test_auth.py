import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from accounts.models import UserProfile

pytestmark = pytest.mark.django_db

REGISTER_URL = "/api/auth/register/"
LOGIN_URL = "/api/auth/login/"
ME_URL = "/api/auth/me/"
ORGANIZER_EVENTS_URL = "/api/organizer/events/"
PASSWORD = "Secur3-Unique!Pass"


def register(client=None, email="client@example.com"):
    client = client or APIClient()
    return client.post(
        REGISTER_URL,
        {"email": email, "password": PASSWORD, "first_name": "Client"},
        format="json",
    )


def test_registration_creates_customer_and_token():
    response = register()
    assert response.status_code == 201
    assert response.data["user"]["email"] == "client@example.com"
    assert response.data["user"]["role"] == "customer"
    user = get_user_model().objects.get(username="client@example.com")
    assert user.profile.is_organizer is False
    assert response.data["token"]


def test_registration_rejects_duplicate_email_case_insensitively():
    assert register().status_code == 201
    response = register(email="CLIENT@example.com")
    assert response.status_code == 400


def test_customer_token_can_read_own_account_but_cannot_manage_events():
    client = APIClient()
    registration = register(client)
    token = registration.data["token"]
    client.credentials(HTTP_AUTHORIZATION=f"Token {token}")

    account = client.get(ME_URL)
    assert account.status_code == 200
    assert account.data["role"] == "customer"

    forbidden = client.post(
        ORGANIZER_EVENTS_URL,
        {
            "title": "Event interdit",
            "slug": "event-interdit",
            "starts_at": "2027-06-01T18:00:00Z",
            "ends_at": "2027-06-01T21:00:00Z",
            "currency": "XAF",
        },
        format="json",
    )
    assert forbidden.status_code == 403


def test_login_uses_email_and_returns_reusable_token():
    register()
    response = APIClient().post(
        LOGIN_URL,
        {"email": "CLIENT@example.com", "password": PASSWORD},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["user"]["role"] == "customer"

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {response.data['token']}")
    assert client.get(ME_URL).status_code == 200


def test_invalid_login_does_not_issue_token():
    register()
    response = APIClient().post(
        LOGIN_URL,
        {"email": "client@example.com", "password": "incorrect-password"},
        format="json",
    )
    assert response.status_code == 400
    assert "token" not in response.data


def test_approved_organizer_can_create_event():
    registration = register()
    user = get_user_model().objects.get(username="client@example.com")
    UserProfile.objects.filter(user=user).update(is_organizer=True)

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {registration.data['token']}")
    response = client.post(
        ORGANIZER_EVENTS_URL,
        {
            "title": "Festival Chapchap",
            "slug": "festival-chapchap",
            "starts_at": "2027-06-01T18:00:00Z",
            "ends_at": "2027-06-01T21:00:00Z",
            "currency": "XAF",
        },
        format="json",
    )
    assert response.status_code == 201
    assert response.data["title"] == "Festival Chapchap"
