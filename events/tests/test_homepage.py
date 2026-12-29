import pytest
from django.test import Client

pytestmark = pytest.mark.django_db


def test_homepage_renders_chapchap_interface():
    response = Client().get("/")
    assert response.status_code == 200
    assert b"Chapchap" in response.content
    assert b"app.js" in response.content
