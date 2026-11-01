from datetime import timedelta

from django.contrib.gis.geos import Point
from django.utils import timezone
from rest_framework import serializers

from apps.sensors.models import SensorReading

# A device clock a few minutes fast is normal. Further ahead is not a
# trustworthy sample time, so the ingest rejects it instead of storing it.
RECORDED_AT_MAX_FUTURE_SKEW = timedelta(minutes=5)


class LocationField(serializers.Field):
    default_error_messages = {
        "invalid": "Location must be an object with numeric lat and lng values.",
    }

    def to_representation(self, value):
        if value is None:
            return None
        return {"lat": value.y, "lng": value.x}

    def to_internal_value(self, data):
        if not isinstance(data, dict) or "lat" not in data or "lng" not in data:
            self.fail("invalid")
        try:
            lat = float(data["lat"])
            lng = float(data["lng"])
        except (TypeError, ValueError):
            self.fail("invalid")
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            self.fail("invalid")
        return Point(lng, lat, srid=4326)


class SensorReadingSerializer(serializers.ModelSerializer):
    location = LocationField()
    # Optional on ingest. Real nodes omit this until NTP has synced; the
    # server then stamps arrival time so rate-of-rise still has a timestamp.
    recorded_at = serializers.DateTimeField(required=False, allow_null=True)

    class Meta:
        model = SensorReading
        fields = (
            "id",
            "device_id",
            "location",
            "water_level_cm",
            "rainfall_mm",
            "temperature_c",
            "humidity_pct",
            "soil_moisture_pct",
            "battery_voltage",
            "is_simulated",
            "data_quality_flags",
            "recorded_at",
            "created_at",
        )
        read_only_fields = ("id", "created_at")

    def validate_recorded_at(self, value):
        if value is None:
            return None
        if timezone.is_naive(value):
            value = timezone.make_aware(value, timezone.get_current_timezone())
        skew = value - timezone.now()
        if skew > RECORDED_AT_MAX_FUTURE_SKEW:
            raise serializers.ValidationError(
                "Must not be more than 5 minutes ahead of the server clock."
            )
        return value

    def create(self, validated_data):
        if validated_data.get("recorded_at") is None:
            validated_data["recorded_at"] = timezone.now()
        return super().create(validated_data)
