"""Reviewer packet: model, baselines, SHAP, sensors, and IKS corroboration."""

from apps.iks.services import corroboration
from apps.sensors.serializers import SensorReadingSerializer

from .baselines import persistence_baseline, threshold_baseline
from .decision import assess_flood_risk
from .lightgbm_model import explain


def _features(readings):
    valid = [reading for reading in readings if reading.water_level_cm is not None]
    if not valid:
        return None
    latest = valid[-1]
    rate = 0.0
    if len(valid) >= 2:
        previous = valid[-2]
        elapsed = (latest.recorded_at - previous.recorded_at).total_seconds() / 60.0
        if elapsed > 0:
            rate = (float(latest.water_level_cm) - float(previous.water_level_cm)) / elapsed
    return {
        "water_level_cm": float(latest.water_level_cm),
        "rainfall_mm": float(latest.rainfall_mm or 0.0),
        "rate_cm_per_min": rate,
        "soil_moisture_pct": float(latest.soil_moisture_pct or 0.0),
    }


def build_review(device_id: str):
    from apps.sensors.models import SensorReading

    readings = list(
        reversed(
            list(
                SensorReading.objects.filter(device_id=device_id).order_by(
                    "-recorded_at", "-created_at", "-pk"
                )[:8]
            )
        )
    )
    features = _features(readings)
    model = explain(**features) if features else None
    return {
        "device_id": device_id,
        "readings": SensorReadingSerializer(readings, many=True).data,
        "gated_decision": assess_flood_risk(device_id).to_dict(),
        "lightgbm": model,
        "threshold_baseline": threshold_baseline(readings),
        "persistence_baseline": persistence_baseline(readings),
        "iks_corroboration": corroboration(),
    }
