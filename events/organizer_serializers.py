from rest_framework import serializers

from .models import Event, TicketCategory


class OrganizerEventInputSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = ["title", "slug", "description", "venue", "starts_at", "ends_at", "currency"]

    def validate(self, attrs):
        if attrs["ends_at"] <= attrs["starts_at"]:
            raise serializers.ValidationError({"ends_at": "La fin doit être postérieure au début."})
        attrs["currency"] = attrs.get("currency", "XAF").upper()
        return attrs


class OrganizerTicketCategoryInputSerializer(serializers.ModelSerializer):
    class Meta:
        model = TicketCategory
        fields = ["name", "description", "price", "capacity"]

    def validate_capacity(self, value):
        if value < 1:
            raise serializers.ValidationError("La capacité doit être supérieure à zéro.")
        if self.instance and value < self.instance.reserved_count + self.instance.sold_count:
            raise serializers.ValidationError("La capacité ne peut pas être inférieure aux billets réservés et vendus.")
        return value
