from django.http import Http404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import Event, TicketCategory
from .serializers import EventSerializer, OrderSerializer, ReservationInputSerializer
from .services import ReservationError, reserve_tickets


@api_view(["GET"])
@permission_classes([AllowAny])
def public_events(request):
    events = Event.objects.filter(status=Event.Status.PUBLISHED).prefetch_related("ticket_categories")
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
