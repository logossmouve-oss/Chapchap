from rest_framework import serializers
from .models import Event, TicketCategory, Order

class TicketCategorySerializer(serializers.ModelSerializer):
    available = serializers.IntegerField(read_only=True)
    class Meta:
        model = TicketCategory
        fields = ["id", "name", "description", "price", "capacity", "available"]

class EventSerializer(serializers.ModelSerializer):
    ticket_categories = TicketCategorySerializer(many=True, read_only=True)
    class Meta:
        model = Event
        fields = ["id", "title", "slug", "description", "venue", "starts_at", "ends_at", "currency", "ticket_categories"]

class ReservationInputSerializer(serializers.Serializer):
    event_id = serializers.IntegerField(min_value=1)
    category_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=10)
    buyer_email = serializers.EmailField()

class OrderSerializer(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = ["id", "reference", "event", "buyer_email", "currency", "total_amount", "status", "expires_at"]
