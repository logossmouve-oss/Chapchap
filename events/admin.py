from django.contrib import admin

from .models import CheckInLog, Event, EventStaff, Order, OrderItem, PaymentAttempt, PaymentWebhookEvent, RefundRequest, Ticket, TicketCategory


class TicketCategoryInline(admin.TabularInline):
    model = TicketCategory
    extra = 0


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "organizer", "starts_at", "status")
    list_filter = ("status", "currency")
    search_fields = ("title", "venue")
    inlines = [TicketCategoryInline]


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("reference", "event", "buyer_email", "total_amount", "status", "expires_at")
    list_filter = ("status", "currency")
    search_fields = ("buyer_email", "reference")
    readonly_fields = ("reference", "created_at", "updated_at")


@admin.register(EventStaff)
class EventStaffAdmin(admin.ModelAdmin):
    list_display = ("event", "user", "role", "is_active")
    list_filter = ("role", "is_active")
    search_fields = ("event__title", "user__email")


@admin.register(PaymentAttempt)
class PaymentAttemptAdmin(admin.ModelAdmin):
    list_display = ("id", "order", "provider", "amount", "currency", "status", "created_at")
    list_filter = ("provider", "status", "currency")
    readonly_fields = ("idempotency_key", "created_at", "updated_at")


@admin.register(RefundRequest)
class RefundRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "order", "status", "requested_at", "reviewed_at")
    list_filter = ("status",)


@admin.register(PaymentWebhookEvent)
class PaymentWebhookEventAdmin(admin.ModelAdmin):
    list_display = ("provider", "event_id", "processed_at")
    readonly_fields = ("provider", "event_id", "payload_digest", "processed_at")


@admin.register(CheckInLog)
class CheckInLogAdmin(admin.ModelAdmin):
    list_display = ("event", "ticket", "scanned_by", "scanned_at")
    list_filter = ("event",)


admin.site.register(Ticket)
admin.site.register(OrderItem)
