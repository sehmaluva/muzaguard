"""Confidence-gated flood-risk decision workflow."""

from dataclasses import asdict, dataclass

from django.conf import settings

from apps.sensors.models import SensorReading

from .fallback import rate_of_rise_assessment
from .model import FloodForecastModel
from .uncertainty import estimate_confidence


@dataclass(frozen=True)
class FloodAssessment:
    status: str
    risk_level: str | None
    confidence: float | None
    explanation: str
    based_on_reading_ids: list[int]

    def to_dict(self):
        return asdict(self)


def assess_flood_risk(device_id: str) -> FloodAssessment:
    """Choose ML prediction, rate-of-rise fallback, or explicit unknown.

    Readings are fetched read-only and ordered chronologically for calculations.
    The ML path is accepted only when its data-adjusted confidence meets the
    configured threshold; otherwise usable water-level pairs receive the
    deterministic fallback.
    """

    max_readings = int(getattr(settings, "FORECASTING_MAX_READINGS", 30))
    queryset = SensorReading.objects.filter(device_id=device_id).order_by(
        "-recorded_at", "-created_at", "-pk"
    )[:max_readings]
    readings = list(reversed(list(queryset)))
    reading_ids = [reading.pk for reading in readings]
    if not readings:
        return FloodAssessment(
            "unknown", None, None, "No sensor readings are available for this device.", []
        )

    forecast = FloodForecastModel().predict(readings)
    confidence = estimate_confidence(readings, forecast)
    threshold = float(getattr(settings, "FORECASTING_CONFIDENCE_THRESHOLD", 0.6))
    valid_water = [r for r in readings if r.water_level_cm is not None]
    if confidence >= threshold and valid_water:
        risk_desc = (
            "Critical river water level breach detected with rapid rate of rise."
            if forecast.risk_level == "high"
            else "Elevated river water level monitored with persistent rainfall."
            if forecast.risk_level == "moderate"
            else "River level within safe seasonal margins."
        )
        return FloodAssessment(
            "ml_prediction",
            forecast.risk_level,
            confidence,
            risk_desc,
            reading_ids,
        )

    if len(valid_water) >= 2:
        fallback = rate_of_rise_assessment(valid_water)
        risk_desc = (
            "Rapid rate of river rise observed across consecutive sensor readings."
            if fallback.risk_level == "high"
            else "Moderate water level increase observed."
            if fallback.risk_level == "moderate"
            else "River level within safe seasonal margins."
        )
        return FloodAssessment(
            "fallback",
            fallback.risk_level,
            confidence,
            risk_desc,
            reading_ids,
        )

    return FloodAssessment(
        "unknown",
        None,
        confidence,
        "River sensor readings unavailable or insufficient for trend evaluation.",
        reading_ids,
    )
