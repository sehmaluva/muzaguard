"""Placeholder uncertainty scoring for forecast inputs."""

from datetime import timedelta
from typing import Sequence

from django.conf import settings

from .model import ForecastResult, SensorReadingLike


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def estimate_confidence(
    readings: Sequence[SensorReadingLike], forecast: ForecastResult
) -> float:
    """Estimate confidence by applying transparent data-quality penalties.

    We start with the model's raw confidence and subtract independent penalties:
    missing required fields (0.10 each per affected reading), false quality
    flags (0.15 each), timestamp gaps beyond the expected interval (0.10 each),
    and an insufficient recent window (0.20). This is intentionally a
    replaceable placeholder for a future ensemble or MC-Dropout estimator.
    """

    if not readings:
        return 0.0

    confidence = float(forecast.raw_confidence)
    missing_penalty = 0.0
    invalid_penalty = 0.0
    for reading in readings:
        missing_penalty += 0.10 * sum(
            getattr(reading, field, None) is None
            for field in ("water_level_cm", "rainfall_mm", "soil_moisture_pct")
        )
        flags = getattr(reading, "data_quality_flags", None) or {}
        for value in flags.values():
            if value is False:
                invalid_penalty += 0.15

    expected_minutes = float(
        getattr(settings, "FORECASTING_EXPECTED_INTERVAL_MINUTES", 5.0)
    )
    ordered = sorted(readings, key=lambda r: r.recorded_at)
    gap_penalty = 0.0
    for previous, current in zip(ordered, ordered[1:]):
        if current.recorded_at - previous.recorded_at > timedelta(
            minutes=expected_minutes
        ):
            gap_penalty += 0.10

    min_readings = int(getattr(settings, "FORECASTING_MIN_READINGS", 3))
    window_minutes = float(
        getattr(settings, "FORECASTING_RECENT_WINDOW_MINUTES", 30.0)
    )
    newest = ordered[-1].recorded_at
    recent_cutoff = newest - timedelta(minutes=window_minutes)
    recent_count = sum(r.recorded_at >= recent_cutoff for r in ordered)
    sparse_penalty = (
        0.20
        if len(ordered) < min_readings or recent_count < min_readings
        else 0.0
    )

    return _clamp(
        confidence - missing_penalty - invalid_penalty - gap_penalty - sparse_penalty
    )
