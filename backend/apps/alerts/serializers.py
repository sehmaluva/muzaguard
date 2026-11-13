from rest_framework import serializers

from apps.core.phone_crypto import hash_phone, normalize_phone, phone_visible_to_user

from .models import Alert, AlertDelivery, AlertRecipient
from .sanitizer import sanitize_error


def _masked(serializer, ciphertext: str) -> str:
    request = serializer.context.get("request")
    user = getattr(request, "user", None)
    return phone_visible_to_user(user, ciphertext)


class AlertDeliverySerializer(serializers.ModelSerializer):
    alert_id = serializers.IntegerField(source="alert.id", read_only=True)
    recipient_phone = serializers.SerializerMethodField()
    error_message = serializers.SerializerMethodField()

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
            "accepted_at",
            "created_at",
        )
        read_only_fields = fields

    def get_recipient_phone(self, obj):
        return _masked(self, obj.recipient_phone_ciphertext)

    def get_error_message(self, obj):
        return sanitize_error(obj.error_message)


class AlertRecipientSerializer(serializers.ModelSerializer):
    phone_number = serializers.CharField(required=False, allow_blank=True, write_only=True)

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
            "ward",
            "village",
            "community_role",
            "iks_banned",
            "registration_status",
            "registration_step",
            "consent_at",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at", "registration_step", "consent_at")

    def validate_name(self, value):
        cleaned = " ".join((value or "").split())
        if not 2 <= len(cleaned) <= 60:
            raise serializers.ValidationError("Name must be 2 to 60 characters.")
        return cleaned

    def validate_village(self, value):
        cleaned = " ".join((value or "").split())
        if cleaned and not 2 <= len(cleaned) <= 60:
            raise serializers.ValidationError("Village must be 2 to 60 characters.")
        return cleaned

    def validate_phone_number(self, value):
        if self.instance is not None:
            raise serializers.ValidationError(
                "Use the admin phone update endpoint to change a phone number."
            )
        normalized = normalize_phone(value)
        if not normalized:
            raise serializers.ValidationError("Enter a valid phone number.")
        if AlertRecipient.objects.filter(phone_hash=hash_phone(normalized)).exists():
            raise serializers.ValidationError(
                "A community member with this phone number is already registered."
            )
        return normalized

    def validate(self, attrs):
        if self.instance is None and not attrs.get("phone_number"):
            raise serializers.ValidationError({"phone_number": "Enter a valid phone number."})
        return attrs

    def create(self, validated_data):
        raw = validated_data.pop("phone_number")
        validated_data.setdefault("registration_status", AlertRecipient.STATUS_COMPLETE)
        if validated_data.get("registration_status") == AlertRecipient.STATUS_COMPLETE:
            validated_data["registration_step"] = AlertRecipient.STEP_DONE
        recipient = AlertRecipient(**validated_data)
        recipient.set_phone(raw)
        recipient.save()
        return recipient

    def update(self, instance, validated_data):
        validated_data.pop("phone_number", None)
        recipient = super().update(instance, validated_data)
        if (
            recipient.registration_status == AlertRecipient.STATUS_COMPLETE
            and recipient.registration_step != AlertRecipient.STEP_DONE
        ):
            recipient.registration_step = AlertRecipient.STEP_DONE
            recipient.save(update_fields=["registration_step", "updated_at"])
        return recipient

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["phone_number"] = _masked(self, instance.phone_ciphertext)
        return data


class AlertSerializer(serializers.ModelSerializer):
    total_recipients = serializers.IntegerField(read_only=True)
    succeeded_count = serializers.IntegerField(read_only=True)
    failed_count = serializers.IntegerField(read_only=True)
    recipient_phone = serializers.SerializerMethodField()
    approved_by_username = serializers.SerializerMethodField()
    reading_id = serializers.IntegerField(read_only=True)
    assessment_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Alert
        fields = (
            "id", "device_id", "risk_level", "forecast_status", "confidence", "explanation",
            "message_sent", "message_shona", "message_english", "channel", "recipient_phone",
            "status", "sandbox_message_id", "approval_reason", "approved_by",
            "approved_by_username",
            "reading_id", "assessment_id", "reading_received_at", "assessment_created_at",
            "breach_detected_at", "queued_at", "approved_at", "rejected_at",
            "created_at", "sent_at", "acknowledged_at", "escalated_at",
            "attention_status", "attention_acknowledged_at", "attention_escalated_at", "routing_note",
            "total_recipients", "succeeded_count", "failed_count",
        )
        read_only_fields = fields

    def get_recipient_phone(self, obj):
        return _masked(self, obj.recipient_phone_ciphertext)

    def get_approved_by_username(self, obj):
        user = obj.approved_by
        return user.get_username() if user else None
