"""Forecast model contract and the current placeholder implementation."""

from dataclasses import dataclass
from typing import Protocol, Sequence

from django.conf import settings


class SensorReadingLike(Protocol):
    """The subset of SensorReading used by forecasting computations."""

    water_level_cm: float | None
    rainfall_mm: float | None
    soil_moisture_pct: float | None
    data_quality_flags: dict
    recorded_at: object


@dataclass(frozen=True)
class ForecastResult:
    risk_score: float
    risk_level: str
    raw_confidence: float


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


class FloodForecastModel:
    """Swappable forecast interface.

    The implementation below is deliberately a placeholder heuristic, not a
    trained CNN-LSTM. A trained model can replace ``predict`` without changing
    the uncertainty or decision-layer contracts.
    """

    def predict(self, readings: Sequence[SensorReadingLike]) -> ForecastResult:
        valid = [r for r in readings if r.water_level_cm is not None]
        if not valid:
            return ForecastResult(0.0, "low", 0.0)

        latest = float(valid[-1].water_level_cm)
        baseline = float(valid[0].water_level_cm)
        trend = latest - baseline
        normal_level = float(getattr(settings, "FORECASTING_NORMAL_WATER_LEVEL_CM", 50.0))
        danger_level = float(getattr(settings, "FORECASTING_DANGER_WATER_LEVEL_CM", 100.0))
        level_component = (latest - normal_level) / max(danger_level - normal_level, 1.0)
        trend_component = trend / max(danger_level - normal_level, 1.0)
        risk_score = _clamp(0.75 * level_component + 0.25 * trend_component)

        if risk_score >= 0.66:
            risk_level = "high"
        elif risk_score >= 0.33:
            risk_level = "moderate"
        else:
            risk_level = "low"

        # The placeholder reports stronger raw confidence with a larger usable
        # water-level window, while uncertainty.py accounts for data quality.
        raw_confidence = _clamp(0.55 + 0.1 * min(len(valid), 4))
        return ForecastResult(risk_score, risk_level, raw_confidence)
