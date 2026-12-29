from django.db import IntegrityError
from django.http import Http404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import IsOrganizer

from .checkin import CheckInError, can_manage_event, scan_ticket
from .models import Event, EventStaff, Order, TicketCategory
from .organizer_serializers import (
    OrganizerEventInputSerializer,
    OrganizerTicketCategoryInputSerializer,
)
from .payments import PaymentSettlementError, create_payment_attempt
from .refunds import RefundError, request_refund, review_refund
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
    buyer = request.user if request.user.is_authenticated else None
    if buyer and buyer.email.lower() != serializer.validated_data["buyer_email"].lower():
        return Response(
            {"detail": "L'adresse e-mail doit correspondre au compte connecté."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    try:
        order = reserve_tickets(**serializer.validated_data, buyer=buyer)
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


@api_view(["GET", "POST"])
@permission_classes([IsOrganizer])
def organizer_staff(request, event_id):
    try:
        event = Event.objects.get(pk=event_id, organizer=request.user)
    except Event.DoesNotExist as exc:
        raise Http404("Événement introuvable.") from exc
    if request.method == "GET":
        staff = event.staff.select_related("user").order_by("created_at")
        return Response([
            {
                "id": item.id,
                "user_id": item.user_id,
                "email": item.user.email,
                "role": item.role,
                "is_active": item.is_active,
            }
            for item in staff
        ])
    email = request.data.get("email")
    role = request.data.get("role", EventStaff.Role.CHECKIN)
    if not isinstance(email, str) or role not in EventStaff.Role.values:
        return Response({"detail": "E-mail et rôle valides obligatoires."}, status=400)
    from django.contrib.auth import get_user_model

    User = get_user_model()
    try:
        user = User.objects.get(email__iexact=email.strip())
    except User.DoesNotExist:
        return Response({"detail": "Le compte doit d'abord être créé."}, status=404)
    if user.pk == request.user.pk:
        return Response({"detail": "L'organisateur ne peut pas s'ajouter comme agent."}, status=400)
    try:
        assignment, created = EventStaff.objects.update_or_create(
            event=event, user=user, defaults={"role": role, "is_active": True}
        )
    except IntegrityError:
        return Response({"detail": "Impossible d'affecter cet agent."}, status=409)
    return Response(
        {"id": assignment.id, "email": user.email, "role": assignment.role},
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@api_view(["DELETE"])
@permission_classes([IsOrganizer])
def organizer_remove_staff(request, event_id, staff_id):
    deleted, _ = EventStaff.objects.filter(
        event_id=event_id, event__organizer=request.user, pk=staff_id
    ).delete()
    if not deleted:
        raise Http404("Agent introuvable.")
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def checkin_scan(request, event_id):
    try:
        event = Event.objects.get(pk=event_id)
    except Event.DoesNotExist as exc:
        raise Http404("Événement introuvable.") from exc
    if not can_manage_event(request.user, event):
        return Response({"detail": "Accès refusé à cet événement."}, status=403)
    payload = request.data.get("qr_payload")
    if not isinstance(payload, str) or len(payload) > 2000:
        return Response({"detail": "QR payload invalide."}, status=400)
    try:
        ticket = scan_ticket(qr_payload=payload, event_id=event_id, scanner=request.user)
    except CheckInError as exc:
        return Response({"detail": str(exc), "code": exc.code}, status=409)
    return Response({
        "status": "accepted",
        "ticket": str(ticket.public_id),
        "event": event.title,
        "checked_in_at": ticket.checked_in_at,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_tickets(request):
    from .models import Ticket

    tickets = Ticket.objects.filter(
        order_item__order__buyer=request.user,
        order_item__order__status=Order.Status.PAID,
    ).select_related("order_item__order", "order_item__ticket_category__event")
    return Response([
        {
            "ticket_id": str(ticket.public_id),
            "event": ticket.order_item.ticket_category.event.title,
            "venue": ticket.order_item.ticket_category.event.venue,
            "starts_at": ticket.order_item.ticket_category.event.starts_at,
            "category": ticket.order_item.ticket_category.name,
            "status": ticket.status,
            "qr_payload": ticket.qr_payload if ticket.status == Ticket.Status.VALID else None,
        }
        for ticket in tickets
    ])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def start_payment(request):
    reference = request.data.get("order_reference")
    email = (request.user.email or "").lower()
    provider = request.data.get("provider")
    if not email or not reference or not provider:
        return Response({"detail": "Commande, compte e-mail et fournisseur obligatoires."}, status=400)
    try:
        attempt = create_payment_attempt(
            order_reference=reference, buyer=request.user, provider=provider
        )
    except (Order.DoesNotExist, PaymentSettlementError) as exc:
        return Response({"detail": str(exc)}, status=409)
    return Response(
        {
            "id": attempt.id,
            "provider": attempt.provider,
            "amount": attempt.amount,
            "currency": attempt.currency,
            "status": attempt.status,
            "message": "Tentative créée. Le fournisseur doit être configuré avant tout paiement.",
        },
        status=201,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def refund_request(request, order_id):
    reason = request.data.get("reason", "")
    try:
        refund = request_refund(
            order_id=order_id, buyer=request.user, reason=reason
        )
    except (Order.DoesNotExist, RefundError) as exc:
        return Response({"detail": str(exc)}, status=409)
    return Response({"id": refund.id, "status": refund.status}, status=201)


@api_view(["GET", "POST"])
@permission_classes([IsOrganizer])
def organizer_refunds(request, event_id):
    try:
        event = Event.objects.get(pk=event_id, organizer=request.user)
    except Event.DoesNotExist as exc:
        raise Http404("Événement introuvable.") from exc
    if request.method == "GET":
        refunds = event.orders.filter(refund_request__isnull=False).select_related(
            "refund_request"
        )
        return Response([
            {
                "id": order.refund_request.id,
                "order_reference": order.reference,
                "amount": order.total_amount,
                "buyer_email": order.buyer_email,
                "reason": order.refund_request.reason,
                "status": order.refund_request.status,
            }
            for order in refunds
        ])
    refund_id = request.data.get("refund_id")
    approve = request.data.get("approve")
    if not isinstance(approve, bool):
        return Response({"detail": "Le champ approve doit être booléen."}, status=400)
    from .models import RefundRequest
    if not RefundRequest.objects.filter(pk=refund_id, order__event=event).exists():
        return Response({"detail": "Demande hors de cet événement."}, status=404)
    try:
        refund = review_refund(refund_id=refund_id, reviewer=request.user, approve=approve)
    except (RefundError, ValueError, TypeError) as exc:
        return Response({"detail": str(exc)}, status=409)
    return Response({"id": refund.id, "status": refund.status})
