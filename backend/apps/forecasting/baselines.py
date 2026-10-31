"""Comparison notes shown beside the operational rate-of-rise rule.

Only the rate-of-rise result (after corroboration) queues a warning. The
persistence note carries the latest water level forward for comparison and
does not create an alert.
"""

from django.conf import settings

from .fallback import NORMAL, rate_of_rise_assessment


def threshold_baseline(readings):
    result = rate_of_rise_assessment(readings)
    if result.risk_level is None:
        return {
            "risk_level": None,
            "explanation": result.explanation,
        }
    return {
        "risk_level": result.risk_level,
        "explanation": result.explanation,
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
    level = "high" if latest >= danger else NORMAL
    return {
        "risk_level": level,
        "explanation": (
            f"Persistence carries the latest water level forward and is not a decision rule. "
            f"The latest level is {latest:g} cm and the comparison danger level is {danger:g} cm, "
            f"so this note says {level}."
        ),
    }
