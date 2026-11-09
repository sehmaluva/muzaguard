"""The rise note is indicative. It does not change the sensor risk."""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.monitoring.models import MonitoringNode
from apps.sensors.models import SensorReading

from .decision import assess_flood_risk


class RiseCauseTests(TestCase):
    def _station(self, device_id="RISE"):
        MonitoringNode.objects.update_or_create(
            device_id=device_id,
            defaults={"name": device_id, "ward": "ward_1", "is_simulated": False},
        )

    def _pair(self, device_id, start, end, wet):
        now = timezone.now()
        SensorReading.objects.create(
            device_id=device_id,
            water_level_cm=start,
            recorded_at=now - timedelta(minutes=30),
            rain_detected=False,
            gps_status=SensorReading.GPS_NO_FIX,
        )
        SensorReading.objects.create(
            device_id=device_id,
            water_level_cm=end,
            recorded_at=now,
            rain_detected=wet,
            data_quality_flags={"rain_detected": wet},
            gps_status=SensorReading.GPS_NO_FIX,
        )

    def test_rising_with_local_rain_names_local_rainfall_and_keeps_the_sensor_level(self):
        self._station()
        self._pair("RISE", 10.0, 19.0, True)
        assessment = assess_flood_risk("RISE")
        self.assertEqual(assessment.sensor_risk_level, "moderate")
        self.assertEqual(assessment.risk_level, "moderate")
        self.assertEqual(assessment.rise_cause, "Local rainfall likely contributing")
        self.assertTrue(assessment.rise_cause_indicative)

    def test_rising_without_local_rain_names_upstream_inflow(self):
        self._station("DRY")
        self._pair("DRY", 10.0, 19.0, False)
        assessment = assess_flood_risk("DRY")
        self.assertEqual(assessment.risk_level, "moderate")
        self.assertEqual(assessment.rise_cause, "Possible upstream inflow or dam release, check upstream reports")

    def test_a_flat_river_has_no_cause_note(self):
        self._station("FLAT")
        self._pair("FLAT", 12.0, 12.0, True)
        assessment = assess_flood_risk("FLAT")
        self.assertEqual(assessment.risk_level, "normal")
        self.assertEqual(assessment.rise_cause, "")

    def test_a_flag_without_the_column_still_counts_as_wet(self):
        self._station("FLAG")
        now = timezone.now()
        SensorReading.objects.create(
            device_id="FLAG",
            water_level_cm=10.0,
            recorded_at=now - timedelta(minutes=30),
            gps_status=SensorReading.GPS_NO_FIX,
        )
        SensorReading.objects.create(
            device_id="FLAG",
            water_level_cm=19.0,
            recorded_at=now,
            data_quality_flags={"rain_detected": True},
            gps_status=SensorReading.GPS_NO_FIX,
        )
        assessment = assess_flood_risk("FLAG")
        self.assertEqual(assessment.risk_level, "moderate")
        self.assertEqual(assessment.rise_cause, "Local rainfall likely contributing")
