from rest_framework import serializers

from .models import Alert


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
