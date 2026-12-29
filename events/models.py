import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Event(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Brouillon"
        PUBLISHED = "published", "Publié"
        CANCELLED = "cancelled", "Annulé"

    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="events"
    )
    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200)
    description = models.TextField(blank=True)
    venue = models.CharField(max_length=255, blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    currency = models.CharField(max_length=3, default="XAF")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organizer", "slug"], name="uniq_event_slug_per_organizer"
            ),
            models.CheckConstraint(
                condition=Q(ends_at__gt=models.F("starts_at")),
                name="event_end_after_start",
            ),
        ]
        ordering = ["starts_at"]

    def __str__(self):
        return self.title


class EventStaff(models.Model):
    class Role(models.TextChoices):
        MANAGER = "manager", "Gestionnaire"
        CHECKIN = "checkin", "Contrôle d'accès"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="staff")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="event_assignments"
    )
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.CHECKIN)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "user"], name="uniq_event_staff_user")
        ]


class TicketCategory(models.Model):
    event = models.ForeignKey(
        Event, on_delete=models.PROTECT, related_name="ticket_categories"
    )
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=255, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    capacity = models.PositiveIntegerField()
    reserved_count = models.PositiveIntegerField(default=0)
    sold_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name="ticket_price_nonnegative"),
            models.CheckConstraint(
                condition=Q(
                    capacity__gte=models.F("reserved_count") + models.F("sold_count")
                ),
                name="ticket_inventory_not_over_capacity",
            ),
        ]

    @property
    def available(self):
        return self.capacity - self.reserved_count - self.sold_count

    def __str__(self):
        return f"{self.event.title} — {self.name}"


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "En attente"
        PAID = "paid", "Payée"
        EXPIRED = "expired", "Expirée"
        CANCELLED = "cancelled", "Annulée"
        REFUND_PENDING = "refund_pending", "Remboursement demandé"
        REFUNDED = "refunded", "Remboursée"

    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="orders")
    buyer_email = models.EmailField()
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name="chapchap_orders",
    )
    currency = models.CharField(max_length=3)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return str(self.reference)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="items")
    ticket_category = models.ForeignKey(TicketCategory, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)


class PaymentAttempt(models.Model):
    class Status(models.TextChoices):
        CREATED = "created", "Créé"
        PENDING = "pending", "En attente"
        SUCCEEDED = "succeeded", "Confirmé"
        FAILED = "failed", "Échoué"
        CANCELLED = "cancelled", "Annulé"

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="payment_attempts")
    provider = models.CharField(max_length=40)
    provider_reference = models.CharField(max_length=160, blank=True)
    idempotency_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.CREATED)
    checkout_url = models.URLField(blank=True)
    failure_code = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "provider_reference"],
                condition=~Q(provider_reference=""),
                name="uniq_payment_provider_reference",
            )
        ]


class PaymentWebhookEvent(models.Model):
    provider = models.CharField(max_length=40)
    event_id = models.CharField(max_length=180)
    payload_digest = models.CharField(max_length=64)
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "event_id"], name="uniq_payment_webhook_event"
            )
        ]


class RefundRequest(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Demandé"
        APPROVED = "approved", "Approuvé"
        REJECTED = "rejected", "Refusé"
        COMPLETED = "completed", "Effectué"

    order = models.OneToOneField(Order, on_delete=models.PROTECT, related_name="refund_request")
    reason = models.TextField(max_length=1000)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.REQUESTED)
    requested_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT
    )


class Ticket(models.Model):
    class Status(models.TextChoices):
        VALID = "valid", "Valide"
        USED = "used", "Utilisé"
        VOID = "void", "Invalidé"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    order_item = models.ForeignKey(OrderItem, on_delete=models.PROTECT, related_name="tickets")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.VALID)
    issued_at = models.DateTimeField(default=timezone.now)
    checked_in_at = models.DateTimeField(null=True, blank=True)

    @property
    def qr_payload(self):
        from django.core import signing

        return signing.dumps(
            {"ticket": str(self.public_id)}, salt="chapchap.ticket.v1", compress=True
        )


class CheckInLog(models.Model):
    ticket = models.OneToOneField(Ticket, on_delete=models.PROTECT, related_name="checkin_log")
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="checkin_logs")
    scanned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    scanned_at = models.DateTimeField(auto_now_add=True)
