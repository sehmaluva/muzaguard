from datetime import timedelta

from django.conf import settings
from django.contrib.gis.geos import Point
from django.utils import timezone
from rest_framework import serializers

from apps.sensors.models import SensorReading

# A device clock a few minutes fast is normal. Further ahead is not a
# trustworthy sample time, so the ingest rejects it instead of storing it.
RECORDED_AT_MAX_FUTURE_SKEW = timedelta(minutes=5)
_NULL_ISLAND = 1e-7
# The repo sketch uses rain_detected. Older posts may use another wet/dry name.
_RAIN_KEYS = ("rain_detected", "raining", "is_raining", "rain", "wet", "rain_wet", "rain_state")
_BUZZER_KEYS = ("buzzer_active", "buzzer", "alarm", "flood_alarm")


def _coerce_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("1", "true", "yes", "wet", "rain", "raining", "on"):
            return True
        if text in ("0", "false", "no", "dry", "off"):
            return False
    return None


def _first_bool(attrs, raw, flags, keys):
    for source in (attrs, raw if isinstance(raw, dict) else {}, flags if isinstance(flags, dict) else {}):
        for key in keys:
            if key not in source:
                continue
            parsed = _coerce_bool(source.get(key))
            if parsed is not None:
                return parsed
    return None


class LocationField(serializers.Field):
    default_error_messages = {
        "invalid": "Location must be an object with numeric lat and lng values.",
    }

    def to_representation(self, value):
        if value is None:
            return None
        return {"lat": value.y, "lng": value.x}

    def to_internal_value(self, data):
        if data is None:
            return None
        if not isinstance(data, dict) or "lat" not in data or "lng" not in data:
            self.fail("invalid")
        try:
            lat = float(data["lat"])
            lng = float(data["lng"])
        except (TypeError, ValueError):
            self.fail("invalid")
        if lat != lat or lng != lng:
            self.fail("invalid")
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            self.fail("invalid")
        if abs(lat) <= _NULL_ISLAND and abs(lng) <= _NULL_ISLAND:
            raise serializers.ValidationError("Coordinates 0,0 are not accepted as a GPS fix.")
        return Point(lng, lat, srid=4326)


class SensorReadingSerializer(serializers.ModelSerializer):
    location = LocationField(required=False, allow_null=True)
    # Optional on ingest. Real nodes omit this until NTP has synced; the
    # server then stamps arrival time so rate-of-rise still has a timestamp.
    recorded_at = serializers.DateTimeField(required=False, allow_null=True)
    rain_detected = serializers.BooleanField(required=False, allow_null=True)
    buzzer_active = serializers.BooleanField(required=False, allow_null=True)
    gps_fix_at = serializers.DateTimeField(required=False, allow_null=True)
    # The station row decides this. A payload cannot mark itself simulated.
    is_simulated = serializers.BooleanField(read_only=True)

    class Meta:
        model = SensorReading
        fields = (
            "id",
            "device_id",
            "location",
            "gps_status",
            "gps_fix_at",
            "gps_satellite_count",
            "water_level_cm",
            "rainfall_mm",
            "rain_detected",
            "buzzer_active",
            "temperature_c",
            "humidity_pct",
            "soil_moisture_pct",
            "battery_voltage",
            "is_simulated",
            "data_quality_flags",
            "recorded_at",
            "created_at",
        )
        read_only_fields = (
            "id",
            "created_at",
            "gps_status",
            "gps_satellite_count",
            "is_simulated",
        )

    def validate_device_id(self, value):
        cleaned = str(value or "").strip()
        if not cleaned or len(cleaned) > 100 or any(ord(char) < 32 for char in cleaned):
            raise serializers.ValidationError("Enter the station id configured on that node.")
        return cleaned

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

    def validate(self, attrs):
        flags = attrs.get("data_quality_flags") or {}
        if not isinstance(flags, dict):
            raise serializers.ValidationError({"data_quality_flags": "Must be an object."})
        location = attrs.get("location")
        if "gps_fix" in flags:
            gps_fix = bool(flags.get("gps_fix"))
        else:
            gps_fix = None
        stale_flag = bool(flags.get("gps_fix_stale"))
        if gps_fix is False:
            # The current sketch sends a placeholder point when it has no fix.
            # Drop that point. Do not plot it.
            attrs["location"] = None
            attrs["gps_status"] = SensorReading.GPS_NO_FIX
            attrs["gps_fix_at"] = None
        elif gps_fix is True:
            if location is None:
                raise serializers.ValidationError({"location": "A GPS fix requires lat and lng."})
            attrs["gps_status"] = SensorReading.GPS_STALE if stale_flag else SensorReading.GPS_FIX
        elif location is None:
            attrs["gps_status"] = SensorReading.GPS_NO_FIX
            attrs["gps_fix_at"] = None
        else:
            attrs["gps_status"] = SensorReading.GPS_UNSPECIFIED
        satellites = flags.get("satellites")
        if type(satellites) is int and 0 <= satellites <= 99:
            attrs["gps_satellite_count"] = satellites
        rain = _first_bool(attrs, self.initial_data, flags, _RAIN_KEYS)
        if rain is not None:
            attrs["rain_detected"] = rain
        buzzer = _first_bool(attrs, self.initial_data, flags, _BUZZER_KEYS)
        if buzzer is not None:
            attrs["buzzer_active"] = buzzer
        return attrs

    def create(self, validated_data):
        if validated_data.get("recorded_at") is None:
            validated_data["recorded_at"] = timezone.now()
        validated_data.setdefault("is_simulated", False)
        self._apply_fix_age(validated_data)
        return super().create(validated_data)

    def _apply_fix_age(self, data):
        status = data.get("gps_status")
        if status not in (SensorReading.GPS_FIX, SensorReading.GPS_STALE):
            return
        recorded = data["recorded_at"]
        flags = data.get("data_quality_flags") or {}
        fix_at = data.get("gps_fix_at")
        age_ms = flags.get("gps_fix_age_ms")
        if fix_at is None and type(age_ms) in (int, float):
            if age_ms >= 0:
                fix_at = recorded - timedelta(milliseconds=float(age_ms))
        if fix_at is None:
            return
        if timezone.is_naive(fix_at):
            fix_at = timezone.make_aware(fix_at, timezone.utc)
        if fix_at - timezone.now() > RECORDED_AT_MAX_FUTURE_SKEW:
            raise serializers.ValidationError(
                {"gps_fix_at": "Must not be more than 5 minutes ahead of the server clock."}
            )
        max_age = timedelta(seconds=float(getattr(settings, "GPS_FIX_MAX_AGE_SECONDS", 180)))
        if recorded - fix_at > max_age:
            data["gps_status"] = SensorReading.GPS_STALE
        data["gps_fix_at"] = fix_at
