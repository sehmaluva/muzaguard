"""Rate-of-rise decision. Community reports are support, not a second risk score.

The sensor rule is the only source of a risk level. The count of distinct
registered reporters is shown beside that level. It does not raise it.
Reports never create a warning on their own.
"""

from dataclasses import asdict, dataclass
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.iks.services import corroboration
from apps.sensors.models import SensorReading

from .fallback import (
    rate_of_rise_assessment,
    rate_window_minutes,
)


@dataclass(frozen=True)
class FloodAssessment:
    status: str
    risk_level: str | None
    confidence: float | None
    explanation: str
    based_on_reading_ids: list[int]
    sensor_risk_level: str | None = None
    rate_cm_per_min: float | None = None
    window_minutes: float | None = None
    elapsed_minutes: float | None = None
    corroboration_status: str = "none"
    corroboration_applied: bool = False
    corroboration_reason: str = ""
    contributing_report_ids: list | None = None
    reading_received_at: object | None = None
    max_gap_minutes: float | None = None
    rise_cause: str = ""
    rise_cause_indicative: bool = True

    def to_dict(self):
        payload = asdict(self)
        if payload.get("contributing_report_ids") is None:
            payload["contributing_report_ids"] = []
        received = payload.get("reading_received_at")
        if hasattr(received, "isoformat"):
            payload["reading_received_at"] = received.isoformat()
        return payload


def apply_corroboration(sensor_level: str | None, rate: float | None, summary: dict):
    """Return the sensor level unchanged, plus support report ids.

    The rate is not used to decide a step. It stays in the sensor explanation.
    ``noted`` means classified reports are on file. ``none`` means the window
    is empty. The applied flag is false. Saved rows that already recorded a
    step are not rewritten.
    """

    del rate
    support_ids = [int(pk) for pk in summary.get("qualifying_report_ids") or []]
    report_ids = [int(pk) for pk in summary.get("report_ids") or []]
    status = "noted" if (support_ids or report_ids) else "none"
    reason = summary.get("reason") or ""
    if sensor_level is None and report_ids:
        reason = f"{reason} There is no sensor band, so these reports do not create a warning.".strip()
    return sensor_level, status, False, reason, support_ids


def reading_is_wet(reading) -> bool:
    if getattr(reading, "rain_detected", None) is True:
        return True
    flags = getattr(reading, "data_quality_flags", None) or {}
    return bool(flags.get("rain_detected"))


def rise_cause_for(device_id: str, rate: float | None, latest_at, window_minutes: float | None) -> str:
    """Indicative only. Does not change the sensor risk level.

    Local rain is any wet plate in the same window the rate uses.
    """

    if rate is None or rate <= 0 or latest_at is None or not window_minutes:
        return ""
    since = latest_at - timedelta(minutes=float(window_minutes))
    wet = False
    rows = SensorReading.objects.filter(device_id=device_id, recorded_at__gte=since).only(
        "rain_detected", "data_quality_flags"
    )
    for row in rows.iterator():
        if reading_is_wet(row):
            wet = True
            break
    if wet:
        return "Local rainfall likely contributing"
    return "Possible upstream inflow or dam release, check upstream reports"


def _compose(*parts: str) -> str:
    kept = [part.strip() for part in parts if part and part.strip()]
    return " ".join(kept)


def corroboration_summary_for_device(device_id: str, now=None) -> dict:
    """Reports for this station's ward only.

    A station with no ward does not borrow another ward's reports, and it does
    not treat every report in the database as local. The IKS inbox still lists
    every report; this summary is the one the alert decision uses.
    """

    from apps.monitoring.models import MonitoringNode

    moment = now or timezone.now()
    from apps.alerts.site import PROJECT_LABEL, effective_real_ward

    node = MonitoringNode.objects.filter(device_id=device_id).only("ward", "is_simulated").first()
    if node is not None and node.is_simulated:
        hours = float(getattr(settings, "IKS_CORROBORATION_HOURS", 12))
        min_reports = int(getattr(settings, "IKS_CORROBORATION_MIN_REPORTS", 2))
        min_confidence = int(getattr(settings, "IKS_CORROBORATION_MIN_CONFIDENCE", 3))
        return {
            "priority": "none",
            "report_count": 0,
            "qualifying_report_count": 0,
            "strong_report_count": 0,
            "window_hours": hours,
            "min_reports": min_reports,
            "min_confidence": min_confidence,
            "reason": "This station is simulated, so community reports were not used and SMS is not sent.",
            "indicators": [],
            "report_ids": [],
            "qualifying_report_ids": [],
            "association": "simulated",
            "ward": "",
        }
    ward, block = effective_real_ward(node.ward if node is not None else "")
    if block or node is None:
        hours = float(getattr(settings, "IKS_CORROBORATION_HOURS", 12))
        min_reports = int(getattr(settings, "IKS_CORROBORATION_MIN_REPORTS", 2))
        min_confidence = int(getattr(settings, "IKS_CORROBORATION_MIN_CONFIDENCE", 3))
        return {
            "priority": "none",
            "report_count": 0,
            "qualifying_report_count": 0,
            "strong_report_count": 0,
            "window_hours": hours,
            "min_reports": min_reports,
            "min_confidence": min_confidence,
            "reason": block or f"No station record exists, so reports were not applied to a guess outside {PROJECT_LABEL}.",
            "indicators": [],
            "report_ids": [],
            "qualifying_report_ids": [],
            "association": "unassigned",
            "ward": "",
        }
    summary = corroboration(moment, ward=ward)
    summary["association"] = "ward"
    summary["ward"] = ward
    return summary


_RANK = {None: 0, "": 0, "normal": 1, "low": 1, "moderate": 2, "high": 3}


def _window_for(device_id: str) -> float:
    from apps.monitoring.models import MonitoringNode

    node = MonitoringNode.objects.filter(device_id=device_id, indoor_demo=True).only(
        "demo_rate_window_minutes"
    ).first()
    if node is None:
        return rate_window_minutes()
    minutes = float(node.demo_rate_window_minutes or 2)
    return minutes if minutes > 0 else 2.0


def _demo_level(device_id: str, shown, rate_level, latest):
    """Raise a bucket station to the higher of the rate rule and the headroom.

    Field stations are unchanged. Headroom is the distance from the sensor
    down to the water, which is container height minus water_level_cm.
    """

    from apps.monitoring.models import MonitoringNode

    node = MonitoringNode.objects.filter(device_id=device_id, indoor_demo=True).first()
    if node is None or latest is None or latest.water_level_cm is None:
        return shown, ""
    height = float(node.demo_height_cm or 30)
    watch = float(node.demo_watch_cm or 10)
    danger = float(node.demo_danger_cm or 5)
    water = float(latest.water_level_cm)
    headroom = height - water
    if headroom <= danger:
        band, name = "high", "Danger"
    elif headroom <= watch:
        band, name = "moderate", "Watch"
    else:
        band, name = "normal", "below watch"
    if rate_level is None:
        combined = band if band in ("moderate", "high") else shown
    elif _RANK[band] > _RANK.get(shown, 0):
        combined = band
    else:
        combined = shown
    note = (
        f"Indoor bucket: {water:g} cm of water in a {height:g} cm container "
        f"({headroom:g} cm from the sensor). "
        f"Watch when the water is within {watch:g} cm of the sensor. "
        f"Danger when it is within {danger:g} cm. This reading is {name}. "
        "The shown risk is the higher of this level and the rate rule. "
        "Coordinator approval is still required before any warning is sent."
    )
    return combined, note


def assess_flood_risk(device_id: str, now=None) -> FloodAssessment:
    """Assess one station from the rate-of-rise rule and current IKS reports.

    The window is anchored on the latest water-level reading, not on a fixed
    count of rows. Corroboration uses wall-clock time so reports filed after
    the previous packet are visible on the next reading.
    """

    moment = now or timezone.now()
    summary = corroboration_summary_for_device(device_id, moment)
    window = _window_for(device_id)
    latest = (
        SensorReading.objects.filter(device_id=device_id, water_level_cm__isnull=False)
        .order_by("-recorded_at", "-created_at", "-pk")
        .first()
    )
    if latest is None:
        level, status, applied, reason, report_ids = apply_corroboration(None, None, summary)
        return FloodAssessment(
            status="unknown",
            risk_level=level,
            confidence=None,
            explanation=reason or "No sensor readings are available for this device.",
            based_on_reading_ids=[],
            sensor_risk_level=None,
            window_minutes=window,
            corroboration_status=status,
            corroboration_applied=applied,
            corroboration_reason=reason,
            contributing_report_ids=report_ids,
            rise_cause="",
        )

    # Fetch twice the window so the one-interval grace can see the previous packet.
    earliest = latest.recorded_at - timedelta(minutes=window * 2)
    readings = list(
        SensorReading.objects.filter(
            device_id=device_id,
            water_level_cm__isnull=False,
            recorded_at__gte=earliest,
        ).order_by("recorded_at", "pk")
    )
    rate = rate_of_rise_assessment(readings, window)
    level, corr_status, applied, reason, report_ids = apply_corroboration(
        rate.risk_level, rate.rate_cm_per_min, summary
    )
    level, demo_note = _demo_level(device_id, level, rate.risk_level, latest)
    decision_status = "rate_of_rise" if rate.risk_level or level else "unknown"
    return FloodAssessment(
        status=decision_status,
        risk_level=level,
        confidence=rate.confidence,
        explanation=_compose(rate.explanation, reason, demo_note),
        based_on_reading_ids=rate.reading_ids,
        sensor_risk_level=rate.risk_level,
        rate_cm_per_min=rate.rate_cm_per_min,
        window_minutes=rate.window_minutes,
        elapsed_minutes=rate.elapsed_minutes,
        corroboration_status=corr_status,
        corroboration_applied=applied,
        corroboration_reason=reason,
        contributing_report_ids=report_ids,
        reading_received_at=latest.created_at,
        max_gap_minutes=rate.max_gap_minutes,
        rise_cause=rise_cause_for(device_id, rate.rate_cm_per_min, latest.recorded_at, rate.window_minutes),
    )
