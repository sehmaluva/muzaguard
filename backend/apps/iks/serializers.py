from django.utils import timezone
from rest_framework import serializers

from apps.core.phone_crypto import phone_visible_to_user
from apps.sensors.serializers import LocationField

from .models import IksReport, Indicator


class IndicatorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Indicator
        fields = (
            "code",
            "name_en",
            "name_sn",
            "category",
            "meaning_en",
            "meaning_sn",
            "season",
            "active",
        )


class IksReportSerializer(serializers.ModelSerializer):
    indicator = IndicatorSerializer(read_only=True)
    indicator_code = serializers.SlugField(write_only=True)
    location = LocationField()
    reported_at = serializers.DateTimeField(required=False)
    reporter_phone_masked = serializers.SerializerMethodField()
    reporter_phone_protected = serializers.SerializerMethodField()

    class Meta:
        model = IksReport
        fields = (
            "id",
            "indicator",
            "indicator_code",
            "source",
            "location",
            "reported_at",
            "confidence",
            "media_type",
            "media_url",
            "media_caption",
            "media_mime_type",
            "notes",
            "raw_message",
            "reporter_phone_masked",
            "reporter_phone_protected",
            "recorded_by",
            "created_at",
        )
        read_only_fields = (
            "id",
            "indicator",
            "source",
            "recorded_by",
            "created_at",
            "reporter_phone_masked",
            "reporter_phone_protected",
        )

    def get_reporter_phone_masked(self, obj):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        return phone_visible_to_user(user, obj.reporter_phone_ciphertext)

    def get_reporter_phone_protected(self, obj):
        return bool(
            obj.reporter_phone_ciphertext
            or obj.reporter_phone_hash
            or obj.reporter_phone_legacy_sha256
        )

    def validate_confidence(self, value):
        if not 1 <= value <= 5:
            raise serializers.ValidationError("Confidence must be from 1 to 5.")
        return value

    def create(self, validated_data):
        code = validated_data.pop("indicator_code")
        try:
            indicator = Indicator.objects.get(code=code, active=True)
        except Indicator.DoesNotExist as exc:
            raise serializers.ValidationError(
                {"indicator_code": "Choose an indicator from the register."}
            ) from exc
        validated_data.setdefault("reported_at", timezone.now())
        return IksReport.objects.create(indicator=indicator, **validated_data)
