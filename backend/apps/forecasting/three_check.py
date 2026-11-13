"""Three-check flood level. No coordinator gate.

1. Level: two consecutive readings at or above the watch line (20 cm).
2. Trend: the last three readings rise at every step (a single spike does not count).
3. Trusted IKS: a recent flood-sign report from a registered trusted reporter.

Normal is no checks. Watch is one. Warning is two. Emergency is all three,
or two consecutive readings at or above the danger line (25 cm) in any month.
Mid-November through March raises confidence. It does not hide a danger-line emergency.
"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.alerts.registration import ROLE_COORDINATOR, ROLE_HEAD, ROLE_IKS_PROVIDER
from apps.monitoring.profile import STATION_PROFILE
from apps.sensors.models import SensorReading

WATCH_WATER_CM = float(STATION_PROFILE["demo_height_cm"]) - float(STATION_PROFILE["demo_watch_cm"])
DANGER_WATER_CM = float(STATION_PROFILE["demo_height_cm"]) - float(STATION_PROFILE["demo_danger_cm"])

LEVEL_NORMAL = "normal"
LEVEL_WATCH = "watch"
LEVEL_WARNING = "warning"
LEVEL_EMERGENCY = "emergency"


def in_flood_season(moment) -> bool:
    """15 November through 31 March, using the station clock."""

    stamp = timezone.localtime(moment) if timezone.is_aware(moment) else moment
    month, day = stamp.month, stamp.day
    if month == 11 and day >= 15:
        return True
    return month in (12, 1, 2, 3)


def _water_rows(device_id):
    return list(
        SensorReading.objects.filter(device_id=device_id, water_level_cm__isnull=False).order_by(
            "recorded_at", "pk"
        )
    )


def level_confirmed(rows) -> bool:
    if len(rows) < 2:
        return False
    return float(rows[-1].water_level_cm) >= WATCH_WATER_CM and float(rows[-2].water_level_cm) >= WATCH_WATER_CM


def danger_confirmed(rows) -> bool:
    if len(rows) < 2:
        return False
    return float(rows[-1].water_level_cm) >= DANGER_WATER_CM and float(rows[-2].water_level_cm) >= DANGER_WATER_CM


def trend_confirmed(rows) -> bool:
    """Two rising steps in a row. One jump that falls back is not a trend."""

    if len(rows) < 3:
        return False
    older = float(rows[-3].water_level_cm)
    middle = float(rows[-2].water_level_cm)
    latest = float(rows[-1].water_level_cm)
    return latest > middle > older


def trusted_report_ids(device_id: str, moment):
    from apps.alerts.models import AlertRecipient
    from apps.alerts.site import effective_real_ward
    from apps.iks.models import IksReport
    from apps.monitoring.models import MonitoringNode

    hours = float(getattr(settings, "IKS_CORROBORATION_HOURS", 12))
    minimum = int(getattr(settings, "IKS_CORROBORATION_MIN_CONFIDENCE", 3))
    node = MonitoringNode.objects.filter(device_id=device_id).only("ward", "is_simulated").first()
    if node is not None and node.is_simulated:
        return []
    ward, block = effective_real_ward(node.ward if node is not None else "")
    if block or node is None:
        return []
    trusted = set(
        AlertRecipient.objects.filter(
            is_active=True,
            registration_status=AlertRecipient.STATUS_COMPLETE,
            community_role__in=(ROLE_HEAD, ROLE_COORDINATOR, ROLE_IKS_PROVIDER),
            iks_banned=False,
        ).values_list("phone_hash", flat=True)
    )
    trusted.discard("")
    if not trusted:
        return []
    since = moment - timedelta(hours=hours)
    rows = (
        IksReport.objects.filter(
            reported_at__gte=since,
            reported_at__lte=moment,
            ward=ward,
            indicator__isnull=False,
            indicator__active=True,
            confidence__gte=minimum,
            reporter_phone_hash__in=trusted,
        )
        .exclude(audio_review="awaiting")
        .order_by("-reported_at", "-pk")
    )
    seen = set()
    chosen = []
    for row in rows:
        if row.reporter_phone_hash in seen:
            continue
        seen.add(row.reporter_phone_hash)
        chosen.append(row.pk)
    return chosen


def combine_checks(*, level: bool, trend: bool, iks: bool, danger: bool, flood_season: bool):
    """Return ``(alert_level, sensor_level, confidence, checks_met)``."""

    if danger:
        sensor = LEVEL_EMERGENCY
        final = LEVEL_EMERGENCY
        met = 3 if iks else 2
    else:
        sensor_count = int(level) + int(trend)
        sensor = (
            LEVEL_WARNING
            if sensor_count >= 2
            else LEVEL_WATCH
            if sensor_count == 1
            else LEVEL_NORMAL
        )
        met = sensor_count + int(iks)
        if met >= 3:
            final = LEVEL_EMERGENCY
        elif met == 2:
            final = LEVEL_WARNING
        elif met == 1:
            final = LEVEL_WATCH
        else:
            final = LEVEL_NORMAL
        # Off season, one check stays at Watch until a second check agrees.
        if not flood_season and met == 1:
            final = LEVEL_WATCH
    if final == LEVEL_EMERGENCY:
        confidence = 0.95
    elif flood_season:
        confidence = 0.85
    else:
        confidence = 0.6
    return final, sensor if not danger else LEVEL_EMERGENCY, confidence, met


def explain(final, *, level, trend, iks, danger, flood_season, water):
    parts = []
    if water is not None:
        parts.append(f"Water {water:g} cm.")
    names = []
    if level:
        names.append("watch line")
    if trend:
        names.append("rising trend")
    if iks:
        names.append("trusted report")
    if danger:
        parts.append("Danger line confirmed on two readings.")
    elif names:
        parts.append("Checks: " + ", ".join(names) + ".")
    else:
        parts.append("No check met.")
    parts.append("Flood season." if flood_season else "Outside flood season.")
    parts.append(f"Level {final}.")
    return " ".join(parts)


def station_decision(device_id: str, moment=None) -> dict:
    moment = moment or timezone.now()
    rows = _water_rows(device_id)
    latest = rows[-1] if rows else None
    water = float(latest.water_level_cm) if latest is not None else None
    level = level_confirmed(rows)
    trend = trend_confirmed(rows)
    danger = danger_confirmed(rows)
    report_ids = trusted_report_ids(device_id, moment)
    iks = bool(report_ids)
    season = in_flood_season(moment)
    final, sensor, confidence, met = combine_checks(
        level=level, trend=trend, iks=iks, danger=danger, flood_season=season
    )
    rate = None
    elapsed = None
    if len(rows) >= 2:
        elapsed = (rows[-1].recorded_at - rows[-2].recorded_at).total_seconds() / 60.0
        if elapsed > 0:
            rate = (float(rows[-1].water_level_cm) - float(rows[-2].water_level_cm)) / elapsed
    return {
        "risk_level": final,
        "sensor_risk_level": sensor,
        "confidence": confidence,
        "checks_met": met,
        "level_check": level,
        "trend_check": trend,
        "iks_check": iks,
        "danger_confirmed": danger,
        "flood_season": season,
        "water_cm": water,
        "rate_cm_per_min": rate,
        "elapsed_minutes": elapsed,
        "based_on_reading_ids": [row.pk for row in rows[-3:]],
        "contributing_report_ids": report_ids,
        "reading_received_at": getattr(latest, "created_at", None),
        "explanation": explain(
            final,
            level=level,
            trend=trend,
            iks=iks,
            danger=danger,
            flood_season=season,
            water=water,
        ),
        "latest": latest,
    }


def evaluate_station(device_id: str, now=None) -> dict:
    """Review-packet view of the same station decision."""

    decision = station_decision(device_id, now)
    level = decision["risk_level"]
    actions = {
        LEVEL_NORMAL: "No public SMS. Buzzer off.",
        LEVEL_WATCH: "Buzzer on. No public SMS yet.",
        LEVEL_WARNING: "Automatic public SMS and buzzer.",
        LEVEL_EMERGENCY: "Automatic public SMS and buzzer.",
    }
    return {
        "rule": "three_check",
        "level": level,
        "flood_season": decision["flood_season"],
        "confidence": "raised" if decision["flood_season"] else "ordinary",
        "automatic_action": actions.get(level, actions[LEVEL_NORMAL]),
        "summary": decision["explanation"],
        "checks": {
            "water_level": {
                "met": bool(decision["level_check"] or decision["danger_confirmed"]),
                "band": "danger" if decision["danger_confirmed"] else "watch" if decision["level_check"] else "none",
                "detail": "Two consecutive readings at watch (20 cm) or danger (25 cm).",
            },
            "rising_trend": {
                "met": bool(decision["trend_check"]),
                "detail": "Two rising steps across the last three readings.",
            },
            "trusted_iks": {
                "met": bool(decision["iks_check"]),
                "detail": "Recent report from a village headman, chief, or IKS provider who is not banned.",
            },
        },
    }
