from rest_framework import serializers

from .models import RiskAssessment


class RiskAssessmentSerializer(serializers.ModelSerializer):
    reading_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = RiskAssessment
        fields = (
            "id",
            "device_id",
            "reading_id",
            "reading_received_at",
            "status",
            "sensor_risk_level",
            "risk_level",
            "rate_cm_per_min",
            "window_minutes",
            "elapsed_minutes",
            "confidence",
            "max_gap_minutes",
            "explanation",
            "corroboration_status",
            "corroboration_applied",
            "corroboration_reason",
            "contributing_report_ids",
            "based_on_reading_ids",
            "created_at",
        )
        read_only_fields = fields
