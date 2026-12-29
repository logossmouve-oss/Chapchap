from django.urls import path
from . import views

urlpatterns = [
    path("events/", views.public_events, name="public-events"),
    path("reservations/", views.create_reservation, name="create-reservation"),
]
