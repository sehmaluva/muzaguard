from datetime import datetime, timedelta, timezone as dt_timezone

from django.contrib.gis.geos import Point
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.alerts.models import AlertRecipient
from apps.alerts.registration import ROLE_HEAD
from apps.forecasting.three_check import (
    danger_confirmed,
    in_flood_season,
    level_confirmed,
    station_decision,
    trend_confirmed,
)
from apps.iks.models import IksReport, Indicator
from apps.monitoring.models import MonitoringNode
from apps.sensors.models import SensorReading


class _Row:
    def __init__(self, level):
        self.water_level_cm = level


class ThreeCheckRuleTests(APITestCase):
    def test_one_spike_is_not_a_trend_or_a_confirmed_line(self):
        rows = [_Row(10), _Row(30), _Row(12)]
        self.assertFalse(trend_confirmed(rows))
        self.assertFalse(level_confirmed(rows))
        self.assertFalse(danger_confirmed(rows))

    def test_two_rising_steps_and_the_watch_line_are_a_warning(self):
        self._levels("NODE-WARN", [18, 21, 23])
        decision = station_decision("NODE-WARN", timezone.now())
        self.assertTrue(decision["level_check"])
        self.assertTrue(decision["trend_check"])
        self.assertEqual(decision["risk_level"], "warning")

    def test_two_danger_readings_are_an_emergency_in_any_month(self):
        self._levels("NODE-DANGER", [26, 27])
        decision = station_decision("NODE-DANGER", datetime(2026, 7, 1, tzinfo=dt_timezone.utc))
        self.assertEqual(decision["risk_level"], "emergency")
        self.assertFalse(decision["flood_season"])

    def test_a_trusted_report_alone_is_watch(self):
        node = MonitoringNode.objects.create(device_id="NODE-IKS", name="Node", ward="ward_1")
        self.assertFalse(node.is_simulated)
        person = AlertRecipient(name="Sabhuku", community_role=ROLE_HEAD, ward="ward_1", is_active=True)
        person.set_phone("+263771110000")
        person.registration_status = AlertRecipient.STATUS_COMPLETE
        person.save()
        indicator, _ = Indicator.objects.get_or_create(
            code="R1",
            defaults={"name_en": "River above tree marks", "name_sn": "Rwizi", "category": "weather", "active": True},
        )
        report = IksReport(
            indicator=indicator,
            source=IksReport.SOURCE_SMS,
            location=Point(31.05, -16.4, srid=4326),
            reported_at=timezone.now(),
            confidence=4,
            ward="ward_1",
        )
        report.set_reporter_phone("+263771110000")
        report.save()
        decision = station_decision("NODE-IKS", timezone.now())
        self.assertTrue(decision["iks_check"])
        self.assertEqual(decision["risk_level"], "watch")

    def test_flood_season_is_mid_november_through_march(self):
        self.assertTrue(in_flood_season(datetime(2026, 11, 15, tzinfo=dt_timezone.utc)))
        self.assertTrue(in_flood_season(datetime(2026, 1, 10, tzinfo=dt_timezone.utc)))
        self.assertFalse(in_flood_season(datetime(2026, 11, 14, tzinfo=dt_timezone.utc)))
        self.assertFalse(in_flood_season(datetime(2026, 4, 1, tzinfo=dt_timezone.utc)))

    def _levels(self, device_id, levels):
        start = timezone.now() - timedelta(minutes=len(levels))
        for index, level in enumerate(levels):
            SensorReading.objects.create(
                device_id=device_id,
                water_level_cm=level,
                recorded_at=start + timedelta(minutes=index),
            )
