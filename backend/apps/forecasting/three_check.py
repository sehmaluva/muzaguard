"""Three-check automatic flood rule.

Check 1, water level: the latest two readings are both at or above watch
(20 cm water, 10 cm gap on the 30 cm station) or both at or above danger
(25 cm water, 5 cm gap).
Check 2, rising trend: the latest three readings make two upward steps.
One spike between them does not count.
Check 3, trusted IKS: a classified flood-sign report in the last 12 hours
from a village head, ward coordinator, or IKS provider who is not banned.

Flood season is 15 November through 31 March and raises a confirmed watch
to Warning. Two consecutive danger readings are Emergency in any month.

Automatic actions:
- Normal: no public SMS, buzzer off
- Watch: buzzer on, no public SMS
- Warning: public SMS and buzzer
- Emergency: public SMS and buzzer
"""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

WATCH_LEVEL_CM = 20.0
DANGER_LEVEL_CM = 25.0
IKS_HOURS = 12

AUTOMATIC_ACTIONS = {
    "normal": "No public SMS. Buzzer off.",
    "watch": "Buzzer on. No public SMS yet.",
    "warning": "Automatic public SMS and buzzer.",
    "emergency": "Automatic public SMS and buzzer.",
}


def in_flood_season(moment) -> bool:
    month_day = (moment.month, moment.day)
    return month_day >= (11, 15) or month_day <= (3, 31)


def _levels(readings) -> list[float]:
    values = []
    for reading in readings:
        level = getattr(reading, "water_level_cm", None)
        if level is None and isinstance(reading, (int, float)):
            values.append(float(reading))
        elif level is not None:
            values.append(float(level))
    return values


def water_level_check(levels: list[float]) -> dict:
    if len(levels) < 2:
        return {
            "met": False,
            "band": "none",
            "detail": "Need two water-level readings.",
        }
    previous, latest = levels[-2], levels[-1]
    if previous >= DANGER_LEVEL_CM and latest >= DANGER_LEVEL_CM:
        return {
            "met": True,
            "band": "danger",
            "detail": "Two consecutive readings at or above danger (25 cm water, 5 cm gap).",
        }
    if previous >= WATCH_LEVEL_CM and latest >= WATCH_LEVEL_CM:
        return {
            "met": True,
            "band": "watch",
            "detail": "Two consecutive readings at or above watch (20 cm water, 10 cm gap).",
        }
    return {
        "met": False,
        "band": "none",
        "detail": "The last two readings are not both at watch or both at danger.",
    }


def rising_trend_check(levels: list[float]) -> dict:
    if len(levels) < 3:
        return {"met": False, "detail": "Need three readings to judge two rising steps."}
    first, second, third = levels[-3], levels[-2], levels[-1]
    if second > first and third > second:
        return {
            "met": True,
            "detail": "Two consecutive rising steps. A single spike does not count.",
        }
    return {"met": False, "detail": "The last three readings are not two rising steps in a row."}


def decide_level(*, water: dict, rising: bool, trusted: bool, flood_season: bool) -> str:
    if water["band"] == "danger":
        return "emergency"
    if water["band"] == "watch" and (flood_season or (rising and trusted)):
        return "warning"
    if water["band"] == "watch" or (rising and trusted):
        return "watch"
    return "normal"


def classify(levels: list[float], *, trusted_report: bool, moment) -> dict:
    water = water_level_check(levels)
    rising = rising_trend_check(levels)
    season = in_flood_season(moment)
    level = decide_level(
        water=water,
        rising=rising["met"],
        trusted=trusted_report,
        flood_season=season,
    )
    summary = (
        f"{level.capitalize()}. "
        f"Water check {'met' if water['met'] else 'not met'}. "
        f"Rising check {'met' if rising['met'] else 'not met'}. "
        f"Trusted IKS {'met' if trusted_report else 'not met'}. "
        f"Flood season {'yes' if season else 'no'}. "
        f"{AUTOMATIC_ACTIONS[level]}"
    )
    return {
        "rule": "three_check",
        "level": level,
        "flood_season": season,
        "confidence": "raised" if season else "ordinary",
        "automatic_action": AUTOMATIC_ACTIONS[level],
        "summary": summary,
        "checks": {
            "water_level": water,
            "rising_trend": rising,
            "trusted_iks": {
                "met": trusted_report,
                "detail": (
                    "A recent flood-sign report from an approved IKS provider, village head, or ward coordinator."
                    if trusted_report
                    else "No recent report from an approved, unbanned IKS reporter."
                ),
            },
        },
    }


def _trusted_report_exists(moment) -> bool:
    from apps.alerts.models import AlertRecipient
    from apps.alerts.trusted import TRUSTED_COMMUNITY_ROLES
    from apps.iks.models import IksReport

    since = moment - timedelta(hours=IKS_HOURS)
    hashes = [
        value
        for value in IksReport.objects.filter(
            reported_at__gte=since,
            reported_at__lte=moment,
            indicator__isnull=False,
        ).values_list("reporter_phone_hash", flat=True)
        if value
    ]
    if not hashes:
        return False
    return AlertRecipient.objects.filter(
        phone_hash__in=hashes,
        iks_banned=False,
        is_active=True,
        registration_status=AlertRecipient.STATUS_COMPLETE,
        community_role__in=TRUSTED_COMMUNITY_ROLES,
    ).exists()


def evaluate_station(device_id: str, now=None) -> dict:
    from apps.sensors.models import SensorReading

    moment = now or timezone.now()
    readings = list(
        SensorReading.objects.filter(device_id=device_id, water_level_cm__isnull=False).order_by(
            "recorded_at", "pk"
        )
    )
    result = classify(
        _levels(readings),
        trusted_report=_trusted_report_exists(moment),
        moment=moment,
    )
    result["device_id"] = device_id
    return result
