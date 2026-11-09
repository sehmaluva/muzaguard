"""Time-window rate-of-rise rule.

Risk is normal, moderate, or high from centimetres per minute. The look-back
is a duration (FORECASTING_RATE_WINDOW_MINUTES), not a count of packets, and
the denominator is the actual elapsed time between the first and last reading
in that window. Nothing in this rule assumes a 5-minute slot, so the same
thresholds apply when the node reports every 5-15 minutes or about once an
hour.
"""

from dataclasses import dataclass
from datetime import timedelta
from typing import Sequence

from django.conf import settings

from .model import SensorReadingLike

NORMAL = "normal"
MODERATE = "moderate"
HIGH = "high"


@dataclass(frozen=True)
class RateOfRiseResult:
    risk_level: str | None
    rate_cm_per_min: float | None
    confidence: float | None
    explanation: str
    reading_ids: list[int]
    window_minutes: float
    elapsed_minutes: float | None
    max_gap_minutes: float | None
    unexpected_gap_count: int


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def rate_window_minutes() -> float:
    return float(getattr(settings, "FORECASTING_RATE_WINDOW_MINUTES", 60.0))


def rate_thresholds() -> tuple[float, float]:
    moderate = float(getattr(settings, "FORECASTING_RATE_MODERATE_CM_PER_MIN", 0.2))
    high = float(getattr(settings, "FORECASTING_RATE_HIGH_CM_PER_MIN", 0.5))
    return moderate, high


def classify_rate(rate: float) -> str:
    """Map a centimetres-per-minute rise onto normal / moderate / high.

    A flat or falling river (rate <= 0) is normal. Thresholds default to
    0.2 cm/min (12 cm/hour) and 0.5 cm/min (30 cm/hour).
    """

    moderate, high = rate_thresholds()
    if rate >= high:
        return HIGH
    if rate >= moderate:
        return MODERATE
    return NORMAL


def _reading_id(reading: SensorReadingLike) -> int | None:
    pk = getattr(reading, "pk", None)
    return int(pk) if pk else None


def select_window(readings: Sequence[SensorReadingLike], window_minutes: float):
    """Pick the readings that define the rate.

    Readings at or after (latest - window) are the window. If that slice has
    only the latest sample, the previous sample is included when it is not
    older than twice the window. That covers an hourly node whose packet is a
    little later than a 60-minute window, without letting a day-old level set
    the rate. The rate still divides by the real elapsed minutes.
    """

    valid = [
        reading
        for reading in readings
        if getattr(reading, "water_level_cm", None) is not None
        and getattr(reading, "recorded_at", None) is not None
    ]
    valid.sort(key=lambda reading: (reading.recorded_at, _reading_id(reading) or 0))
    if not valid:
        return []
    latest = valid[-1]
    cutoff = latest.recorded_at - timedelta(minutes=window_minutes)
    in_window = [reading for reading in valid if reading.recorded_at >= cutoff]
    if len(in_window) >= 2:
        return in_window
    grace_start = cutoff - timedelta(minutes=window_minutes)
    prior = [
        reading
        for reading in valid
        if grace_start <= reading.recorded_at < cutoff
    ]
    if prior and in_window:
        return [prior[-1], *in_window]
    return in_window


def sampling_confidence(ordered: Sequence[SensorReadingLike]) -> tuple[float, float | None, int]:
    """Score sampling gaps. This score does not change the risk level.

    A gap is unexpected only when it is longer than
    ``expected_interval_minutes * gap_tolerance``. The expected interval
    defaults to 15 minutes, matching the firmware. A steady 15-minute or
    hourly schedule is not punished for failing a 5-minute grid. Set
    FORECASTING_EXPECTED_INTERVAL_MINUTES to the real send interval (60 for
    an hourly node) so only genuinely missed packets lower the score.
    """

    if len(ordered) < 2:
        return 0.0, None, 0
    expected = float(getattr(settings, "FORECASTING_EXPECTED_INTERVAL_MINUTES", 15.0))
    tolerance = float(getattr(settings, "FORECASTING_GAP_TOLERANCE", 1.5))
    limit = expected * max(tolerance, 1.0)
    max_gap = 0.0
    unexpected = 0
    for previous, current in zip(ordered, ordered[1:]):
        gap = (current.recorded_at - previous.recorded_at).total_seconds() / 60.0
        if gap > max_gap:
            max_gap = gap
        if gap > limit:
            unexpected += 1
    return _clamp(1.0 - 0.10 * unexpected), max_gap, unexpected


def rate_of_rise_assessment(
    readings: Sequence[SensorReadingLike], window_minutes: float | None = None
) -> RateOfRiseResult:
    """Assess risk from the net rise over the configured time window.

    ``window_minutes`` overrides the 60-minute field window. The indoor demo
    passes its own short window. Field stations leave it unset.
    """

    window = rate_window_minutes() if window_minutes is None else float(window_minutes)
    selected = select_window(readings, window)
    ids = [pk for reading in selected if (pk := _reading_id(reading))]
    if len(selected) < 2:
        return RateOfRiseResult(
            None,
            None,
            0.0 if selected else None,
            (
                f"Fewer than two water-level readings in the last {window:g} minutes, "
                "so the rate of rise is unknown."
                if selected
                else "No water-level readings are available for a rate of rise."
            ),
            ids,
            window,
            None,
            None,
            0,
        )

    first, last = selected[0], selected[-1]
    elapsed = (last.recorded_at - first.recorded_at).total_seconds() / 60.0
    if elapsed <= 0:
        return RateOfRiseResult(
            None,
            None,
            0.0,
            "Readings in the rate window share a timestamp, so a rate of rise cannot be calculated.",
            ids,
            window,
            0.0,
            0.0,
            0,
        )

    rate = (float(last.water_level_cm) - float(first.water_level_cm)) / elapsed
    level = classify_rate(rate)
    confidence, max_gap, unexpected = sampling_confidence(selected)
    moderate, high = rate_thresholds()
    explanation = (
        f"Rate of rise is {rate:.3f} cm/min over {elapsed:.1f} minutes "
        f"(window {window:g} minutes; moderate at {moderate:g} cm/min, "
        f"high at {high:g} cm/min). Sensor level before corroboration: {level}."
    )
    if unexpected:
        expected = float(getattr(settings, "FORECASTING_EXPECTED_INTERVAL_MINUTES", 15.0))
        tolerance = float(getattr(settings, "FORECASTING_GAP_TOLERANCE", 1.5))
        explanation += (
            f" {unexpected} gap(s) exceeded {expected:g} minutes times tolerance {tolerance:g}. "
            "The rate uses the actual elapsed time, not a 5-minute grid, and the gap note "
            "does not change the level."
        )
    return RateOfRiseResult(
        level,
        rate,
        confidence,
        explanation,
        ids,
        window,
        elapsed,
        max_gap,
        unexpected,
    )
