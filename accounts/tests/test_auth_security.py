import pytest
from rest_framework.test import APIClient

from accounts.tests.test_auth import ME_URL, PASSWORD, register

pytestmark = pytest.mark.django_db


def test_logout_revokes_the_account_token():
    client = APIClient()
    registration = register(client)
    token = registration.data["token"]
    client.credentials(HTTP_AUTHORIZATION=f"Token {token}")

    assert client.get(ME_URL).status_code == 200
    response = client.post("/api/auth/logout/")
    assert response.status_code == 204
    assert client.get(ME_URL).status_code == 401
