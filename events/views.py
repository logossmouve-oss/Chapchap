from django.http import Http404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.permissions import IsOrganizer

from .models import Event, TicketCategory
from .organizer_serializers import (
    OrganizerEventInputSerializer,
    OrganizerTicketCategoryInputSerializer,
)
from .serializers import EventSerializer, OrderSerializer, ReservationInputSerializer
from .services import ReservationError, reserve_tickets


@api_view(["GET"])
@permission_classes([AllowAny])
def public_events(request):
    events = Event.objects.filter(status=Event.Status.PUBLISHED).prefetch_related(
        "ticket_categories"
    )
    return Response(EventSerializer(events, many=True).data)


@api_view(["POST"])
@permission_classes([AllowAny])
def create_reservation(request):
    serializer = ReservationInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        order = reserve_tickets(**serializer.validated_data)
    except (Event.DoesNotExist, TicketCategory.DoesNotExist) as exc:
        raise Http404("Événement ou catégorie de billets indisponible.") from exc
    except ReservationError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
    return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)


@api_view(["GET", "POST"])
@permission_classes([IsOrganizer])
def organizer_events(request):
    if request.method == "GET":
        events = Event.objects.filter(organizer=request.user).prefetch_related(
            "ticket_categories"
        )
        return Response(EventSerializer(events, many=True).data)
    serializer = OrganizerEventInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    event = serializer.save(organizer=request.user)
    return Response(EventSerializer(event).data, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([IsOrganizer])
def organizer_create_category(request, event_id):
    try:
        event = Event.objects.get(pk=event_id, organizer=request.user)
    except Event.DoesNotExist as exc:
        raise Http404("Événement introuvable.") from exc
    if event.status != Event.Status.DRAFT:
        return Response(
            {"detail": "Les catégories ne peuvent être modifiées que sur un brouillon."},
            status=status.HTTP_409_CONFLICT,
        )
    serializer = OrganizerTicketCategoryInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    category = serializer.save(event=event)
    return Response(
        {
            "id": category.id,
            "name": category.name,
            "price": category.price,
            "capacity": category.capacity,
            "available": category.available,
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([IsOrganizer])
def organizer_publish_event(request, event_id):
    try:
        event = Event.objects.get(pk=event_id, organizer=request.user)
    except Event.DoesNotExist as exc:
        raise Http404("Événement introuvable.") from exc
    if event.status != Event.Status.DRAFT:
        return Response(
            {"detail": "Seul un brouillon peut être publié."},
            status=status.HTTP_409_CONFLICT,
        )
    if not event.ticket_categories.filter(is_active=True, capacity__gt=0).exists():
        return Response(
            {"detail": "Ajoutez au moins une catégorie de billets avant publication."},
            status=status.HTTP_409_CONFLICT,
        )
    event.status = Event.Status.PUBLISHED
    event.save(update_fields=["status", "updated_at"])
    return Response(EventSerializer(event).data)
