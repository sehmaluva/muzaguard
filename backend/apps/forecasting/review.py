"""Reviewer packet: rate-of-rise decision, sensor window, and IKS reports."""

from datetime import timedelta

from apps.sensors.models import SensorReading
from apps.sensors.serializers import SensorReadingSerializer

from .baselines import persistence_baseline, threshold_baseline
from .decision import assess_flood_risk, corroboration_summary_for_device
from .fallback import rate_window_minutes
from .three_check import evaluate_station


def build_review(device_id: str):
    assessment = assess_flood_risk(device_id)
    window = float(assessment.window_minutes or rate_window_minutes())
    latest = (
        SensorReading.objects.filter(device_id=device_id)
        .order_by("-recorded_at", "-created_at", "-pk")
        .first()
    )
    readings = []
    if latest is not None:
        cutoff = latest.recorded_at - timedelta(minutes=window * 2)
        readings = list(
            SensorReading.objects.filter(device_id=device_id, recorded_at__gte=cutoff).order_by(
                "recorded_at", "pk"
            )
        )
        if len(readings) > 180:
            readings = readings[-180:]
    return {
        "device_id": device_id,
        "readings": SensorReadingSerializer(readings, many=True).data,
        "gated_decision": assessment.to_dict(),
        "threshold_baseline": threshold_baseline(readings),
        "persistence_baseline": persistence_baseline(readings),
        "iks_corroboration": corroboration_summary_for_device(device_id),
        "three_check": evaluate_station(device_id),
    }
