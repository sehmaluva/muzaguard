"""Rate-of-rise assessment used when model confidence is insufficient."""

from typing import Sequence

from django.conf import settings

from .model import ForecastResult, SensorReadingLike


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def rate_of_rise_assessment(readings: Sequence[SensorReadingLike]) -> ForecastResult:
    """Assess risk from centimetres per minute using the two latest valid values.

    Moderate and high thresholds default to 0.2 and 0.5 cm/minute and are
    configurable through Django settings. Other sensor fields are intentionally
    ignored so this path remains useful during partial sensor degradation.
    """

    valid = sorted(
        (r for r in readings if r.water_level_cm is not None),
        key=lambda r: r.recorded_at,
    )
    if len(valid) < 2:
        return ForecastResult(0.0, "low", 0.0)

    first, last = valid[0], valid[-1]
    elapsed_minutes = (last.recorded_at - first.recorded_at).total_seconds() / 60.0
    if elapsed_minutes <= 0:
        return ForecastResult(0.0, "low", 0.0)

    rate = (float(last.water_level_cm) - float(first.water_level_cm)) / elapsed_minutes
    moderate = float(getattr(settings, "FORECASTING_RATE_MODERATE_CM_PER_MIN", 0.2))
    high = float(getattr(settings, "FORECASTING_RATE_HIGH_CM_PER_MIN", 0.5))
    if rate >= high:
        risk_level = "high"
    elif rate >= moderate:
        risk_level = "moderate"
    else:
        risk_level = "low"
    risk_score = _clamp(rate / max(high, 0.001)) if rate > 0 else 0.0
    return ForecastResult(risk_score, risk_level, 1.0)
