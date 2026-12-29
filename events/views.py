from io import BytesIO
from uuid import UUID

import qrcode
from django.db import IntegrityError
from django.http import HttpResponse
from django.db.models import Count, Sum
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
from .payments import PaymentSettlementError, confirm_verified_payment, create_payment_attempt
from .payment_providers import InvalidWebhook, get_provider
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
    if not email or not reference or not isinstance(provider, str):
        return Response({"detail": "Commande, compte e-mail et fournisseur obligatoires."}, status=400)
    try:
        reference = str(UUID(str(reference)))
    except (ValueError, TypeError, AttributeError):
        return Response({"detail": "Référence de commande invalide."}, status=400)
    adapter = get_provider(provider)
    if adapter is None:
        return Response(
            {"detail": "Ce fournisseur de paiement n’est pas encore configuré."}, status=503
        )
    try:
        attempt = create_payment_attempt(
            order_reference=reference, buyer=request.user, provider=provider
        )
    except (Order.DoesNotExist, PaymentSettlementError) as exc:
        return Response({"detail": str(exc)}, status=409)
    try:
        session = adapter.create_checkout(
            order=attempt.order, idempotency_key=str(attempt.idempotency_key)
        )
    except Exception:
        attempt.status = "failed"
        attempt.failure_code = "provider_checkout_unavailable"
        attempt.save(update_fields=["status", "failure_code", "updated_at"])
        return Response({"detail": "Le fournisseur n’a pas pu créer le paiement."}, status=502)
    attempt.status = "pending"
    attempt.provider_reference = session.provider_reference
    attempt.checkout_url = session.checkout_url
    attempt.save(update_fields=["status", "provider_reference", "checkout_url", "updated_at"])
    return Response(
        {
            "id": attempt.id,
            "provider": attempt.provider,
            "amount": attempt.amount,
            "currency": attempt.currency,
            "status": attempt.status,
            "checkout_url": attempt.checkout_url,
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



@api_view(["POST"])
@permission_classes([AllowAny])
def payment_webhook(request, provider_code):
    adapter = get_provider(provider_code)
    if adapter is None:
        return Response({"detail": "Fournisseur non configuré."}, status=404)
    try:
        verified = adapter.verify_webhook(request)
    except InvalidWebhook as exc:
        return Response({"detail": str(exc)}, status=400)
    try:
        order = confirm_verified_payment(
            payment_attempt_id=verified.payment_attempt_id,
            provider_event_id=verified.event_id,
            payload_digest=verified.payload_digest,
            provider_reference=verified.provider_reference,
            received_amount=verified.amount,
            received_currency=verified.currency,
        )
    except PaymentSettlementError as exc:
        return Response({"detail": str(exc)}, status=409)
    return Response({"status": "paid", "order_reference": order.reference})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_orders(request):
    orders = Order.objects.filter(buyer=request.user).order_by("-created_at")
    return Response(OrderSerializer(orders, many=True).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def cancel_my_order(request, order_id):
    from .services import cancel_reservation

    try:
        cancelled = cancel_reservation(order_id=order_id, buyer=request.user)
    except Order.DoesNotExist as exc:
        raise Http404("Commande introuvable.") from exc
    except ReservationError as exc:
        return Response({"detail": str(exc)}, status=409)
    if not cancelled:
        return Response({"detail": "Cette commande ne peut plus être annulée."}, status=409)
    return Response({"status": "cancelled"})



@api_view(["GET"])
@permission_classes([AllowAny])
def public_event_detail(request, event_id):
    try:
        event = Event.objects.prefetch_related("ticket_categories").get(
            pk=event_id, status=Event.Status.PUBLISHED
        )
    except Event.DoesNotExist as exc:
        raise Http404("Événement introuvable.") from exc
    return Response(EventSerializer(event).data)


@api_view(["PATCH"])
@permission_classes([IsOrganizer])
def organizer_update_category(request, event_id, category_id):
    try:
        category = TicketCategory.objects.select_related("event").get(
            pk=category_id, event_id=event_id, event__organizer=request.user
        )
    except TicketCategory.DoesNotExist as exc:
        raise Http404("Catégorie introuvable.") from exc
    if category.event.status != Event.Status.DRAFT:
        return Response({"detail": "Modification réservée aux événements en brouillon."}, status=409)
    serializer = OrganizerTicketCategoryInputSerializer(
        category, data=request.data, partial=True
    )
    serializer.is_valid(raise_exception=True)
    category = serializer.save()
    return Response({
        "id": category.id,
        "name": category.name,
        "description": category.description,
        "price": category.price,
        "capacity": category.capacity,
        "available": category.available,
    })


@api_view(["DELETE"])
@permission_classes([IsOrganizer])
def organizer_delete_category(request, event_id, category_id):
    try:
        category = TicketCategory.objects.get(
            pk=category_id, event_id=event_id, event__organizer=request.user
        )
    except TicketCategory.DoesNotExist as exc:
        raise Http404("Catégorie introuvable.") from exc
    if category.event.status != Event.Status.DRAFT:
        return Response({"detail": "Suppression réservée aux événements en brouillon."}, status=409)
    if category.reserved_count or category.sold_count or category.orderitem_set.exists():
        return Response({"detail": "Une catégorie liée à une commande ne peut être supprimée."}, status=409)
    category.delete()
    return Response(status=204)


@api_view(["GET"])
@permission_classes([IsOrganizer])
def organizer_dashboard(request, event_id):
    try:
        event = Event.objects.get(pk=event_id, organizer=request.user)
    except Event.DoesNotExist as exc:
        raise Http404("Événement introuvable.") from exc
    orders = event.orders.all()
    paid = orders.filter(status__in=[Order.Status.PAID, Order.Status.REFUND_PENDING])
    totals = paid.aggregate(revenue=Sum("total_amount"), count=Count("id"))
    return Response({
        "event_id": event.id,
        "title": event.title,
        "status": event.status,
        "orders_total": orders.count(),
        "orders_pending": orders.filter(status=Order.Status.PENDING).count(),
        "orders_paid": totals["count"] or 0,
        "revenue": totals["revenue"] or 0,
        "tickets_sold": sum(item.sold_count for item in event.ticket_categories.all()),
        "tickets_reserved": sum(item.reserved_count for item in event.ticket_categories.all()),
        "tickets_available": sum(item.available for item in event.ticket_categories.all()),
        "checkins": event.checkin_logs.count(),
    })


@api_view(["GET"])
@permission_classes([IsOrganizer])
def organizer_orders(request, event_id):
    try:
        event = Event.objects.get(pk=event_id, organizer=request.user)
    except Event.DoesNotExist as exc:
        raise Http404("Événement introuvable.") from exc
    orders = event.orders.order_by("-created_at")[:200]
    return Response([
        {
            "reference": order.reference,
            "buyer_email": order.buyer_email,
            "total_amount": order.total_amount,
            "currency": order.currency,
            "status": order.status,
            "created_at": order.created_at,
            "expires_at": order.expires_at,
        }
        for order in orders
    ])



@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_ticket_qr(request, public_id):
    from .models import Ticket

    try:
        ticket = Ticket.objects.select_related("order_item__order").get(
            public_id=public_id,
            order_item__order__buyer=request.user,
            order_item__order__status=Order.Status.PAID,
            status=Ticket.Status.VALID,
        )
    except Ticket.DoesNotExist as exc:
        raise Http404("Billet introuvable ou non disponible.") from exc
    image = qrcode.make(ticket.qr_payload)
    output = BytesIO()
    image.save(output, format="PNG")
    response = HttpResponse(output.getvalue(), content_type="image/png")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_events(request):
    from django.db.models import Q

    events = Event.objects.filter(
        Q(organizer=request.user) | Q(staff__user=request.user, staff__is_active=True)
    ).distinct().order_by("starts_at")
    return Response([
        {
            "id": event.id,
            "title": event.title,
            "role": "organizer" if event.organizer_id == request.user.id else "staff",
        }
        for event in events
    ])
