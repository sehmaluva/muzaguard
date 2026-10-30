from django.contrib.gis.geos import Point
from rest_framework import serializers

from apps.sensors.models import SensorReading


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
