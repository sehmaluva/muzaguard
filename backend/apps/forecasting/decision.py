"""Rate-of-rise decision, with one-step IKS corroboration.

The sensor rule is the only source of a risk level. Community reports can
raise normal to moderate, or moderate to high, when they agree with a rising
trend. They never create or raise an alert while the river is flat or falling,
and a level that is already high stays high.
"""

from dataclasses import asdict, dataclass
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.iks.services import corroboration
from apps.sensors.models import SensorReading

from .fallback import (
    HIGH,
    MODERATE,
    NORMAL,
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

    def to_dict(self):
        payload = asdict(self)
        if payload.get("contributing_report_ids") is None:
            payload["contributing_report_ids"] = []
        received = payload.get("reading_received_at")
        if hasattr(received, "isoformat"):
            payload["reading_received_at"] = received.isoformat()
        return payload


def _step_up(level: str) -> str:
    if level == NORMAL:
        return MODERATE
    if level == MODERATE:
        return HIGH
    return HIGH


def apply_corroboration(sensor_level: str | None, rate: float | None, summary: dict):
    """Return level, status, applied, reason, and contributing report ids.

    ``raised`` means the level was increased. ``noted`` means reports were in
    the window but the level was not increased. ``none`` means the window was empty.
    """

    qualifying_ids = [int(pk) for pk in summary.get("qualifying_report_ids") or []]
    report_ids = [int(pk) for pk in summary.get("report_ids") or []]
    agrees = summary.get("priority") == "raised"
    rising = rate is not None and rate > 0

    if sensor_level is None:
        if report_ids:
            return (
                None,
                "noted",
                False,
                (
                    "Community reports are on file, but there is no rising sensor trend, "
                    "so they do not create or raise an alert. "
                    f"Report ids: {report_ids}."
                ),
                report_ids,
            )
        return None, "none", False, summary.get("reason") or "", []

    if agrees and rising and sensor_level in (NORMAL, MODERATE):
        raised = _step_up(sensor_level)
        return (
            raised,
            "raised",
            True,
            (
                f"Sensor trend is rising at {rate:.3f} cm/min ({sensor_level}). "
                f"{len(qualifying_ids)} community report(s) in the corroboration window agree, "
                f"so the level is raised from {sensor_level} to {raised}. "
                f"Report ids: {qualifying_ids}."
            ),
            qualifying_ids,
        )

    if agrees and rising and sensor_level == HIGH:
        return (
            HIGH,
            "noted",
            False,
            (
                "Sensor trend is already high. Agreeing community reports are noted "
                "and do not raise the level further. "
                f"Report ids: {qualifying_ids}."
            ),
            qualifying_ids,
        )

    if agrees and not rising:
        return (
            sensor_level,
            "noted",
            False,
            (
                "Community reports meet the corroboration bar, but the sensor shows no rising trend, "
                "so the level was not raised and reports alone do not create an alert. "
                f"Report ids: {qualifying_ids}."
            ),
            qualifying_ids,
        )

    if report_ids:
        return (
            sensor_level,
            "noted",
            False,
            summary.get("reason") or "Community reports were noted and did not raise the level.",
            report_ids,
        )
    return sensor_level, "none", False, summary.get("reason") or "", []


def _compose(rate_explanation: str, corroboration_reason: str) -> str:
    parts = [part.strip() for part in (rate_explanation, corroboration_reason) if part and part.strip()]
    return " ".join(parts)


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


def assess_flood_risk(device_id: str, now=None) -> FloodAssessment:
    """Assess one station from the rate-of-rise rule and current IKS reports.

    The window is anchored on the latest water-level reading, not on a fixed
    count of rows. Corroboration uses wall-clock time so reports filed after
    the previous packet are visible on the next reading.
    """

    moment = now or timezone.now()
    summary = corroboration_summary_for_device(device_id, moment)
    window = rate_window_minutes()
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
    rate = rate_of_rise_assessment(readings)
    level, corr_status, applied, reason, report_ids = apply_corroboration(
        rate.risk_level, rate.rate_cm_per_min, summary
    )
    decision_status = "rate_of_rise" if rate.risk_level else "unknown"
    return FloodAssessment(
        status=decision_status,
        risk_level=level,
        confidence=rate.confidence,
        explanation=_compose(rate.explanation, reason),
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
    )
