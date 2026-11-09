import re

from rest_framework import serializers

from apps.alerts.registration import match_ward
from apps.alerts.site import PROJECT_WARD
from apps.monitoring.models import MonitoringNode

_DEVICE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_SENSOR_FIELDS = {"lat", "lng", "latitude", "longitude", "location", "gps_status", "water_level_cm"}


class MonitoringNodeUpdateSerializer(serializers.ModelSerializer):
    """Coordinator fields only. A request cannot mark a station simulated or set its key."""

    ward = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = MonitoringNode
        fields = (
            "name",
            "ward",
            "village",
            "indoor_demo",
            "demo_height_cm",
            "demo_watch_cm",
            "demo_danger_cm",
            "demo_rate_window_minutes",
        )

    def validate_name(self, value):
        cleaned = (value or "").strip()
        if len(cleaned) > 150:
            raise serializers.ValidationError("Name is too long.")
        return cleaned

    def validate_ward(self, value):
        cleaned = (value or "").strip()
        if not cleaned:
            return ""
        matched = match_ward(cleaned)
        if not matched:
            raise serializers.ValidationError("Choose Chadereka Ward 1 or Other. An unknown ward is left unchanged.")
        return matched

    def validate(self, attrs):
        height = attrs.get("demo_height_cm", getattr(self.instance, "demo_height_cm", 30))
        watch = attrs.get("demo_watch_cm", getattr(self.instance, "demo_watch_cm", 10))
        danger = attrs.get("demo_danger_cm", getattr(self.instance, "demo_danger_cm", 5))
        _check_demo(height, watch, danger)
        _check_window(attrs.get("demo_rate_window_minutes", getattr(self.instance, "demo_rate_window_minutes", 2)))
        return attrs

    def validate_village(self, value):
        cleaned = (value or "").strip()
        if len(cleaned) > 100:
            raise serializers.ValidationError("Village is too long.")
        return cleaned


class MonitoringNodeCreateSerializer(serializers.Serializer):
    """Admin setup. Position and water level are not accepted."""

    device_id = serializers.CharField()
    name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    village = serializers.CharField(required=False, allow_blank=True, max_length=100)
    ward = serializers.CharField(required=False, allow_blank=True)
    is_simulated = serializers.BooleanField(required=False, default=False)
    indoor_demo = serializers.BooleanField(required=False, default=False)
    demo_height_cm = serializers.FloatField(required=False, default=30)
    demo_watch_cm = serializers.FloatField(required=False, default=10)
    demo_danger_cm = serializers.FloatField(required=False, default=5)
    demo_rate_window_minutes = serializers.FloatField(required=False, default=2)
    provision_node_key = serializers.BooleanField(required=False, default=False)
    node_key = serializers.CharField(required=False, allow_blank=True, write_only=True)

    def validate(self, attrs):
        incoming = set(getattr(self, "initial_data", {}) or {})
        if incoming & _SENSOR_FIELDS:
            raise serializers.ValidationError(
                "A station's position and water level come from the sensor, not from this form."
            )
        device_id = (attrs.get("device_id") or "").strip()
        if not _DEVICE_ID.match(device_id):
            raise serializers.ValidationError(
                {"device_id": "Use 1 to 100 letters, numbers, dots, hyphens, or underscores."}
            )
        attrs["device_id"] = device_id
        attrs["name"] = (attrs.get("name") or "").strip() or device_id
        attrs["village"] = (attrs.get("village") or "").strip()
        raw_ward = (attrs.get("ward") or "").strip()
        matched = match_ward(raw_ward) if raw_ward else ""
        if raw_ward and not matched:
            raise serializers.ValidationError({"ward": "Choose Chadereka Ward 1 or Other."})
        if attrs.get("is_simulated"):
            attrs["ward"] = matched
        else:
            attrs["ward"] = matched or PROJECT_WARD
        key = (attrs.get("node_key") or "").strip()
        if key and len(key) < 8:
            raise serializers.ValidationError({"node_key": "A station key must be at least 8 characters."})
        if key and attrs.get("provision_node_key"):
            raise serializers.ValidationError("Provide a station key or ask for one to be issued, not both.")
        attrs["node_key"] = key
        _check_demo(attrs.get("demo_height_cm", 30), attrs.get("demo_watch_cm", 10), attrs.get("demo_danger_cm", 5))
        _check_window(attrs.get("demo_rate_window_minutes", 2))
        return attrs


def _check_demo(height, watch, danger):
    if height <= 0 or watch < 0 or danger < 0:
        raise serializers.ValidationError(
            "Demo distances must be zero or more, and the container height must be above zero."
        )
    if danger > watch:
        raise serializers.ValidationError(
            "Danger distance must be closer to the sensor than the watch distance."
        )
    if watch >= height:
        raise serializers.ValidationError("Watch distance must be shorter than the container height.")


def _check_window(minutes):
    if minutes is None:
        return
    if not (0.5 <= float(minutes) <= 15):
        raise serializers.ValidationError("The Indoor bucket rate window must be between 0.5 and 15 minutes.")
