from django.contrib import admin

from .models import Event, Order, OrderItem, Ticket, TicketCategory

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

admin.site.register(Ticket)
admin.site.register(OrderItem)
