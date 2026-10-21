from django.utils import timezone
from rest_framework import serializers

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
            "reporter_phone_hash",
            "recorded_by",
            "created_at",
        )
        read_only_fields = ("id", "indicator", "source", "recorded_by", "created_at")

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
