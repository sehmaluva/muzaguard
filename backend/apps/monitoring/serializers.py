from rest_framework import serializers

from apps.alerts.registration import WARD_CHOICES
from apps.monitoring.models import MonitoringNode

_WARD_KEYS = {key for key, _label in WARD_CHOICES}


class MonitoringNodeUpdateSerializer(serializers.ModelSerializer):
    """Coordinator fields only. A request cannot mark a station simulated or set its key."""

    class Meta:
        model = MonitoringNode
        fields = ("name", "ward", "village")

    def validate_name(self, value):
        cleaned = (value or "").strip()
        if len(cleaned) > 150:
            raise serializers.ValidationError("Name is too long.")
        return cleaned

    def validate_ward(self, value):
        cleaned = (value or "").strip()
        if cleaned and cleaned not in _WARD_KEYS:
            raise serializers.ValidationError("Choose a known ward or leave it unset.")
        return cleaned

    def validate_village(self, value):
        cleaned = (value or "").strip()
        if len(cleaned) > 100:
            raise serializers.ValidationError("Village is too long.")
        return cleaned
