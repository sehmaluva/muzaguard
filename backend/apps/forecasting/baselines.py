"""Threshold-rule and persistence baselines shown beside the model."""

from django.conf import settings

from .fallback import rate_of_rise_assessment


def threshold_baseline(readings):
    valid = [reading for reading in readings if reading.water_level_cm is not None]
    if len(valid) < 2:
        return {
            "risk_level": None,
            "explanation": "The threshold rule needs two water-level readings.",
        }
    result = rate_of_rise_assessment(valid)
    moderate = float(getattr(settings, "FORECASTING_RATE_MODERATE_CM_PER_MIN", 0.2))
    high = float(getattr(settings, "FORECASTING_RATE_HIGH_CM_PER_MIN", 0.5))
    return {
        "risk_level": result.risk_level,
        "explanation": (
            f"Threshold rule on rate of rise. Moderate at {moderate:g} cm/min "
            f"and high at {high:g} cm/min. Result: {result.risk_level}."
        ),
    }


def persistence_baseline(readings):
    valid = [reading for reading in readings if reading.water_level_cm is not None]
    if not valid:
        return {
            "risk_level": None,
            "explanation": "Persistence has no water-level reading to carry forward.",
        }
    latest = float(valid[-1].water_level_cm)
    danger = float(getattr(settings, "FORECASTING_DANGER_WATER_LEVEL_CM", 100.0))
    level = "high" if latest >= danger else "low"
    return {
        "risk_level": level,
        "explanation": (
            f"Persistence carries the latest state forward. "
            f"The latest level is {latest:g} cm and the danger level is {danger:g} cm, "
            f"so the baseline says {level}."
        ),
    }
