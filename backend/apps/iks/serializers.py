from django.utils import timezone
from rest_framework import serializers

from apps.core.phone_crypto import phone_visible_to_user
from apps.sensors.serializers import LocationField

from .models import IksMedia, IksReport, Indicator


class IndicatorSerializer(serializers.ModelSerializer):
    group_en = serializers.SerializerMethodField()
    group_sn = serializers.SerializerMethodField()

    def get_group_en(self, obj):
        from .registry import GROUPS
        return next((g["en"] for g in GROUPS if g["code"] == obj.category), obj.category)

    def get_group_sn(self, obj):
        from .registry import GROUPS
        return next((g["sn"] for g in GROUPS if g["code"] == obj.category), obj.category)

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
            "active", "group_en", "group_sn", "source_citation", "source_url", "translation_draft",
        )


class IksMediaSerializer(serializers.ModelSerializer):
    """Metadata only. The bytes are served by an authenticated download view."""

    url = serializers.SerializerMethodField()

    class Meta:
        model = IksMedia
        fields = ("id", "kind", "content_type", "size", "filename", "url")

    def get_url(self, obj):
        return f"/iks/reports/{obj.report_id}/media/{obj.id}/"


class IksReportSerializer(serializers.ModelSerializer):
    indicator = IndicatorSerializer(read_only=True, allow_null=True)
    matched_indicators = IndicatorSerializer(many=True, read_only=True)
    indicator_code = serializers.SlugField(write_only=True)
    location = LocationField()
    reported_at = serializers.DateTimeField(required=False)
    reporter_phone_masked = serializers.SerializerMethodField()
    reporter_phone_protected = serializers.SerializerMethodField()
    classification = serializers.SerializerMethodField()
    media_files = IksMediaSerializer(many=True, read_only=True)

    class Meta:
        model = IksReport
        fields = (
            "id",
            "indicator",
            "matched_indicators",
            "indicator_code",
            "classification",
            "source", "language", "group",
            "ward",
            "location",
            "reported_at",
            "submitted_at",
            "audio_review",
            "confidence",
            "media_type",
            "media_url",
            "media_caption",
            "media_mime_type",
            "media_files",
            "notes",
            "raw_message",
            "reporter_phone_masked",
            "reporter_phone_protected",
            "recorded_by",
            "read_at",
            "read_by",
            "created_at",
        )
        read_only_fields = (
            "id",
            "indicator",
            "matched_indicators",
            "classification",
            "source", "language", "group",
            "ward",
            "submitted_at",
            "audio_review",
            "recorded_by",
            "read_at",
            "read_by",
            "created_at",
            "reporter_phone_masked",
            "reporter_phone_protected",
            "media_files",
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

    def get_classification(self, obj):
        return "classified" if obj.indicator_id else "unclassified"

    def validate_ward(self, value):
        from apps.alerts.registration import WARD_CHOICES

        cleaned = (value or "").strip()
        if cleaned and cleaned not in dict(WARD_CHOICES):
            raise serializers.ValidationError("Choose a known ward or leave it unset.")
        return cleaned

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
        validated_data["group"] = indicator.category
        report = IksReport.objects.create(indicator=indicator, **validated_data)
        report.matched_indicators.add(indicator)
        return report
