"""Reporter corroboration raises one step only with rising sensor water."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.gis.geos import Point
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.alerts.models import Alert, AlertRecipient
from apps.alerts.services import station_alert_scope, trigger_alert_for_device
from apps.iks.models import IksReport, Indicator
from apps.monitoring.models import MonitoringNode
from apps.sensors.models import SensorReading

from .decision import assess_flood_risk


@override_settings(IKS_CORROBORATION_MIN_CONFIDENCE=3, IKS_CORROBORATION_HOURS=12)
class SupportCountTests(TestCase):
    def _reading(self, device_id, when, water):
        return SensorReading.objects.create(
            device_id=device_id,
            water_level_cm=water,
            recorded_at=when,
            gps_status=SensorReading.GPS_NO_FIX,
        )

    def _people(self, count, ward="ward_1", confidence=4, phone_base=770040000):
        indicator = Indicator.objects.get(code="R1")
        now = timezone.now()
        created = []
        for index in range(count):
            report = IksReport(
                indicator=indicator,
                source=IksReport.SOURCE_USSD,
                location=Point(31.05, -16.4, srid=4326),
                reported_at=now - timedelta(minutes=index + 1),
                confidence=confidence,
                ward=ward,
            )
            report.set_reporter_phone(f"+263{phone_base + index}")
            report.save()
            created.append(report)
        return created

    def _band(self, device_id, band):
        latest = timezone.now()
        MonitoringNode.objects.update_or_create(
            device_id=device_id,
            defaults={"name": device_id, "ward": "ward_1", "is_simulated": False},
        )
        if band == "unknown":
            return
        if band == "normal":
            self._reading(device_id, latest - timedelta(minutes=30), 10.0)
            self._reading(device_id, latest, 13.0)
        elif band == "moderate":
            self._reading(device_id, latest - timedelta(minutes=30), 10.0)
            self._reading(device_id, latest, 19.0)
        else:
            self._reading(device_id, latest - timedelta(minutes=10), 10.0)
            self._reading(device_id, latest, 25.0)

    def test_support_counts_raise_one_step_only_when_sensor_is_rising(self):
        for band in ("normal", "moderate", "high", "unknown"):
            for count in (0, 1, 2, 3, 5):
                IksReport.objects.all().delete()
                device_id = f"{band[:3].upper()}-{count}"
                self._band(device_id, band)
                if count:
                    self._people(count, phone_base=771100000)
                assessment = assess_flood_risk(device_id)
                expected = None if band == "unknown" else band
                self.assertEqual(assessment.sensor_risk_level, expected, device_id)
                expected_risk = {"normal":"moderate","moderate":"high"}.get(expected, expected) if count >= 2 and expected else expected
                self.assertEqual(assessment.risk_level, expected_risk, device_id)
                self.assertEqual(assessment.corroboration_applied, count >= 2 and expected in ("normal","moderate"), device_id)
                self.assertEqual(len(assessment.contributing_report_ids), count, device_id)
                if count:
                    self.assertIn("not a measured probability", assessment.corroboration_reason)

    def test_same_number_and_other_ward_and_audio_do_not_add_support(self):
        self._band("EDGE", "normal")
        first = self._people(1, phone_base=772000001)[0]
        repeat = IksReport(
            indicator=first.indicator,
            source=IksReport.SOURCE_WHATSAPP,
            location=Point(31.05, -16.4, srid=4326),
            reported_at=timezone.now(),
            confidence=5,
            ward="ward_1",
        )
        repeat.set_reporter_phone("0772000001")
        repeat.save()
        self._people(2, ward="other", phone_base=773000001)
        waiting = IksReport(
            indicator=first.indicator,
            source=IksReport.SOURCE_WHATSAPP,
            location=Point(31.05, -16.4, srid=4326),
            reported_at=timezone.now(),
            confidence=5,
            ward="ward_1",
            media_type="audio",
            audio_review="awaiting",
        )
        waiting.set_reporter_phone("+263774000001")
        waiting.save()
        missing = IksReport.objects.create(
            indicator=first.indicator,
            source=IksReport.SOURCE_USSD,
            location=Point(31.05, -16.4, srid=4326),
            reported_at=timezone.now(),
            confidence=5,
            ward="ward_1",
        )
        assessment = assess_flood_risk("EDGE")
        self.assertEqual(assessment.risk_level, "normal")
        self.assertEqual(assessment.contributing_report_ids, [repeat.pk])
        self.assertNotIn(first.pk, assessment.contributing_report_ids)
        self.assertNotIn(missing.pk, assessment.contributing_report_ids)
        self.assertNotIn(waiting.pk, assessment.contributing_report_ids)

    def test_more_reports_do_not_open_another_warning(self):
        self._band("QUEUE", "moderate")
        AlertRecipient.objects.create(
            name="Resident",
            phone_number="+263775000001",
            role=AlertRecipient.ROLE_COMMUNITY,
            ward="ward_1",
        )
        with patch("apps.alerts.tasks.deliver_duty_notice.delay") as duty, patch(
            "apps.alerts.tasks.run_backup_escalation.apply_async"
        ):
            with self.captureOnCommitCallbacks(execute=True):
                first = trigger_alert_for_device("QUEUE")
                self._people(5, phone_base=776000001)
                second = trigger_alert_for_device("QUEUE")
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].pk, second[0].pk)
        self.assertEqual(Alert.objects.filter(device_id="QUEUE").count(), 1)
        self.assertEqual(first[0].status, Alert.STATUS_PENDING)
        self.assertEqual(first[0].risk_level, "moderate")
        self.assertEqual(duty.call_count, 1)
        again = assess_flood_risk("QUEUE")
        self.assertEqual(again.risk_level, "high")
        self.assertEqual(len(again.contributing_report_ids), 5)

    def test_simulated_station_is_still_blocked(self):
        MonitoringNode.objects.create(device_id="SIM-SUP", ward="ward_1", is_simulated=True)
        self._people(5)
        ward, block = station_alert_scope("SIM-SUP")
        self.assertEqual(ward, "")
        self.assertIn("simulated", block)
