from rest_framework import serializers

from .models import Alert, AlertRecipient
from .phones import normalize_phone


class AlertRecipientSerializer(serializers.ModelSerializer):
    class Meta:
        model = AlertRecipient
        fields = (
            "id",
            "name",
            "phone_number",
            "role",
            "preferred_channel",
            "preferred_language",
            "registered_via",
            "village",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_phone_number(self, value):
        normalized = normalize_phone(value)
        if not normalized:
            raise serializers.ValidationError("Enter a valid phone number.")
        return normalized


class AlertSerializer(serializers.ModelSerializer):
    class Meta:
        model = Alert
        fields = (
            "id", "device_id", "risk_level", "forecast_status", "confidence", "explanation",
            "message_sent", "message_shona", "message_english", "channel", "recipient_phone",
            "status", "sandbox_message_id", "approval_reason", "approved_by",
            "breach_detected_at", "queued_at", "approved_at", "rejected_at",
            "created_at", "sent_at", "acknowledged_at", "escalated_at",
        )
        read_only_fields = fields
