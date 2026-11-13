"""Per-station map summary. One station's readings never enter another's rate."""

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.alerts.registration import WARD_CHOICES
from apps.forecasting.decision import assess_flood_risk
from apps.monitoring.models import MonitoringNode
from apps.monitoring.profile import STATION_PROFILE
from apps.sensors.models import SensorReading

logger = logging.getLogger(__name__)

WARD_LABELS = dict(WARD_CHOICES)
_ALERT_LEVELS = {"moderate", "high"}


def stale_after_minutes() -> float:
    return float(getattr(settings, "NODE_READING_STALE_MINUTES", 45))


def ward_label(ward: str) -> str:
    return WARD_LABELS.get(ward or "", "")


def _gps_payload(device_id: str, latest: SensorReading | None):
    """Last real stored point. Missing GPS stays null. Never (0, 0)."""

    if latest is None:
        return {
            "status": "none",
            "lat": None,
            "lng": None,
            "fix_at": None,
            "satellites": None,
            "from_reading_at": None,
            "is_last_known": False,
            "label": "No reading yet",
        }

    point_reading = latest if latest.location is not None else (
        SensorReading.objects.filter(device_id=device_id, location__isnull=False)
        .exclude(gps_status=SensorReading.GPS_NO_FIX)
        .order_by("-recorded_at", "-created_at", "-pk")
        .first()
    )
    if point_reading is None or point_reading.location is None:
        return {
            "status": "no_fix",
            "lat": None,
            "lng": None,
            "fix_at": None,
            "satellites": latest.gps_satellite_count,
            "from_reading_at": latest.recorded_at.isoformat(),
            "is_last_known": False,
            "label": "No GPS fix",
        }

    status = point_reading.gps_status or SensorReading.GPS_UNSPECIFIED
    last_known = point_reading.pk != latest.pk or status in (
        SensorReading.GPS_STALE,
        SensorReading.GPS_UNSPECIFIED,
    )
    if status == SensorReading.GPS_FIX and not last_known:
        label = "Live GPS fix"
    elif status == SensorReading.GPS_UNSPECIFIED:
        label = "Stored location from before GPS validity was recorded"
    else:
        label = "Last known fix"
    fix_at = point_reading.gps_fix_at or point_reading.recorded_at
    return {
        "status": "stale" if last_known and status == SensorReading.GPS_FIX else status,
        "lat": point_reading.location.y,
        "lng": point_reading.location.x,
        "fix_at": fix_at.isoformat() if fix_at else None,
        "satellites": point_reading.gps_satellite_count,
        "from_reading_at": point_reading.recorded_at.isoformat(),
        "is_last_known": last_known,
        "label": label,
    }


def summarize_node(node: MonitoringNode, now=None) -> dict:
    moment = now or timezone.now()
    latest = (
        SensorReading.objects.filter(device_id=node.device_id)
        .order_by("-recorded_at", "-created_at", "-pk")
        .first()
    )
    assessment = assess_flood_risk(node.device_id, now=moment)
    level = assessment.risk_level
    if latest is None:
        contact = "silent"
        age = None
    else:
        age = (moment - latest.recorded_at).total_seconds() / 60.0
        contact = "stale" if age > stale_after_minutes() else "reporting"
    alert_state = "alert" if level in _ALERT_LEVELS else "none"
    from apps.alerts.site import PROJECT_LABEL, PROJECT_WARD, classify_stored_ward

    stored = (node.ward or "").strip()
    kind = classify_stored_ward(stored)
    if node.is_simulated:
        ward = stored
        association = "simulated"
        association_note = "Simulated station. It is shown on the map and is not used for live SMS."
    elif kind == "other":
        ward = stored
        association = "other"
        association_note = (
            f"Stored as outside {PROJECT_LABEL}. It is not included in {PROJECT_LABEL} warnings."
        )
    elif kind == "conflict":
        ward = stored
        association = "conflict"
        association_note = (
            f"Stored ward {stored!r} is not {PROJECT_LABEL}. It was left unchanged and is not used for SMS."
        )
    else:
        ward = PROJECT_WARD
        association = "ward"
        association_note = (
            f"Project site {PROJECT_LABEL}. Warnings stay inside this site. "
            "An explicit other ward and simulated stations are not included."
        )
    gps = _gps_payload(node.device_id, latest)
    map_point = None
    if gps["lat"] is not None and gps["lng"] is not None:
        if abs(gps["lat"]) > 1e-7 or abs(gps["lng"]) > 1e-7:
            map_point = {
                "lat": gps["lat"],
                "lng": gps["lng"],
                "kind": gps["status"],
                "label": gps["label"],
            }
    return {
        "device_id": node.device_id,
        "name": node.name or node.device_id,
        "ward": ward,
        "ward_label": ward_label(ward),
        "village": node.village or "",
        "is_simulated": node.is_simulated,
        "indoor_demo": STATION_PROFILE["indoor_demo"],
        "demo_height_cm": STATION_PROFILE["demo_height_cm"],
        "demo_watch_cm": STATION_PROFILE["demo_watch_cm"],
        "demo_danger_cm": STATION_PROFILE["demo_danger_cm"],
        "demo_rate_window_minutes": STATION_PROFILE["demo_rate_window_minutes"],
        "has_node_key": bool(node.node_key_hash),
        "hardware_note": node.hardware_note
        or (
            "GPS module model and wiring are not verified."
            if not node.is_simulated
            else "Simulated station; public warnings disabled."
        ),
        "association": association,
        "association_note": association_note,
        "contact": contact,
        "alert_level": level,
        "alert_state": alert_state,
        "decision_status": assessment.status,
        "rate_cm_per_min": assessment.rate_cm_per_min,
        "decision_explanation": assessment.explanation,
        "corroboration_status": assessment.corroboration_status,
        "corroboration_reason": assessment.corroboration_reason,
        "water_level_cm": None if latest is None else latest.water_level_cm,
        "last_reading_at": None if latest is None else latest.recorded_at.isoformat(),
        "reading_age_minutes": None if age is None else round(age, 1),
        "gps": gps,
        "map_point": map_point,
    }


def _unavailable_summary(node: MonitoringNode) -> dict:
    """A station row the map can still list when that station's summary fails.

    A bad geometry or a missing column (alerts 0013/0014 before migrate) must
    not turn the whole ``/api/monitoring/nodes/`` response into an HTML 500.
    """

    return {
        "device_id": node.device_id,
        "name": node.name or node.device_id,
        "ward": node.ward or "",
        "ward_label": ward_label(node.ward or ""),
        "village": node.village or "",
        "is_simulated": node.is_simulated,
        "indoor_demo": STATION_PROFILE["indoor_demo"],
        "demo_height_cm": STATION_PROFILE["demo_height_cm"],
        "demo_watch_cm": STATION_PROFILE["demo_watch_cm"],
        "demo_danger_cm": STATION_PROFILE["demo_danger_cm"],
        "demo_rate_window_minutes": STATION_PROFILE["demo_rate_window_minutes"],
        "has_node_key": bool(node.node_key_hash),
        "hardware_note": node.hardware_note or "",
        "association": "simulated" if node.is_simulated else "unassigned",
        "association_note": "This station could not be summarized.",
        "contact": "silent",
        "alert_level": None,
        "alert_state": "none",
        "decision_status": "unknown",
        "rate_cm_per_min": None,
        "decision_explanation": "This station could not be summarized.",
        "corroboration_status": "none",
        "corroboration_reason": "",
        "water_level_cm": None,
        "last_reading_at": None,
        "reading_age_minutes": None,
        "gps": {
            "status": "none",
            "lat": None,
            "lng": None,
            "fix_at": None,
            "satellites": None,
            "from_reading_at": None,
            "is_last_known": False,
            "label": "No reading yet",
        },
        "map_point": None,
    }


def summarize_nodes(now=None) -> dict:
    moment = now or timezone.now()
    nodes = []
    for node in MonitoringNode.objects.all():
        try:
            nodes.append(summarize_node(node, now=moment))
        except Exception:
            logger.exception("Station summary failed for %s", node.device_id)
            nodes.append(_unavailable_summary(node))
    counts = {"reporting": 0, "stale": 0, "alert": 0, "silent": 0, "simulated": 0}
    for node in nodes:
        if node["is_simulated"]:
            counts["simulated"] += 1
        if node["contact"] == "silent":
            counts["silent"] += 1
        elif node["contact"] == "stale":
            counts["stale"] += 1
        elif node["alert_state"] != "alert":
            counts["reporting"] += 1
        if node["alert_state"] == "alert":
            counts["alert"] += 1
    from apps.alerts.site import PROJECT_LABEL, PROJECT_WARD

    return {
        "counts": counts,
        "stale_after_minutes": stale_after_minutes(),
        "project_site": {"ward": PROJECT_WARD, "label": PROJECT_LABEL},
        "nodes": nodes,
    }


def reading_is_fresh(recorded_at, now=None) -> bool:
    moment = now or timezone.now()
    return recorded_at >= moment - timedelta(minutes=stale_after_minutes())
