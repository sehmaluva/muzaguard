from rest_framework import serializers

from .models import Alert, AlertDelivery, AlertRecipient
from .phones import normalize_phone


class AlertDeliverySerializer(serializers.ModelSerializer):
    alert_id = serializers.IntegerField(source="alert.id", read_only=True)

    class Meta:
        model = AlertDelivery
        fields = (
            "id",
            "alert_id",
            "recipient_phone",
            "recipient_name",
            "channel",
            "language",
            "message_text",
            "status",
            "sandbox_message_id",
            "error_message",
            "sent_at",
            "created_at",
        )
        read_only_fields = fields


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
        extra_kwargs = {
            "phone_number": {"validators": []},
        }

    def validate_phone_number(self, value):
        normalized = normalize_phone(value)
        if not normalized:
            raise serializers.ValidationError("Enter a valid phone number.")
        qs = AlertRecipient.objects.filter(phone_number=normalized)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A community member with this phone number is already registered.")
        return normalized


class AlertSerializer(serializers.ModelSerializer):
    total_recipients = serializers.IntegerField(read_only=True)
    succeeded_count = serializers.IntegerField(read_only=True)
    failed_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Alert
        fields = (
            "id", "device_id", "risk_level", "forecast_status", "confidence", "explanation",
            "message_sent", "message_shona", "message_english", "channel", "recipient_phone",
            "status", "sandbox_message_id", "approval_reason", "approved_by",
            "breach_detected_at", "queued_at", "approved_at", "rejected_at",
            "created_at", "sent_at", "acknowledged_at", "escalated_at",
            "total_recipients", "succeeded_count", "failed_count",
        )
        read_only_fields = fields
