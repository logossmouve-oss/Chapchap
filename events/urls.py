from django.urls import path
from . import views

urlpatterns = [
    path("events/", views.public_events, name="public-events"),
    path("reservations/", views.create_reservation, name="create-reservation"),
    path("organizer/events/", views.organizer_events, name="organizer-events"),
    path("organizer/events/<int:event_id>/categories/", views.organizer_create_category, name="organizer-create-category"),
    path("organizer/events/<int:event_id>/publish/", views.organizer_publish_event, name="organizer-publish-event"),
]
