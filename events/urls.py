from django.urls import path

from . import views

urlpatterns = [
    path("events/", views.public_events, name="public-events"),
    path("events/<int:event_id>/", views.public_event_detail, name="public-event-detail"),
    path("reservations/", views.create_reservation, name="create-reservation"),
    path("organizer/events/", views.organizer_events, name="organizer-events"),
    path("organizer/events/<int:event_id>/categories/", views.organizer_create_category, name="organizer-create-category"),
    path("organizer/events/<int:event_id>/categories/<int:category_id>/", views.organizer_update_category, name="organizer-update-category"),
    path("organizer/events/<int:event_id>/categories/<int:category_id>/delete/", views.organizer_delete_category, name="organizer-delete-category"),
    path("organizer/events/<int:event_id>/dashboard/", views.organizer_dashboard, name="organizer-dashboard"),
    path("organizer/events/<int:event_id>/orders/", views.organizer_orders, name="organizer-orders"),
    path("organizer/events/<int:event_id>/publish/", views.organizer_publish_event, name="organizer-publish-event"),
    path("organizer/events/<int:event_id>/staff/", views.organizer_staff, name="organizer-staff"),
    path("organizer/events/<int:event_id>/staff/<int:staff_id>/", views.organizer_remove_staff, name="organizer-remove-staff"),
    path("organizer/events/<int:event_id>/check-in/", views.checkin_scan, name="event-check-in"),
    path("organizer/events/<int:event_id>/refunds/", views.organizer_refunds, name="organizer-refunds"),
    path("my/tickets/", views.my_tickets, name="my-tickets"),
    path("my/tickets/<uuid:public_id>/qr.png", views.my_ticket_qr, name="my-ticket-qr"),
    path("my/orders/", views.my_orders, name="my-orders"),
    path("my/events/", views.my_events, name="my-events"),
    path("my/orders/<int:order_id>/cancel/", views.cancel_my_order, name="cancel-my-order"),
    path("payments/start/", views.start_payment, name="start-payment"),
    path("payments/webhooks/<str:provider_code>/", views.payment_webhook, name="payment-webhook"),
    path("orders/<int:order_id>/refund/", views.refund_request, name="refund-request"),
]
