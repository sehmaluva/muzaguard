import csv
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Profile
from apps.forecasting.models import RiskAssessment
from apps.monitoring.models import MonitoringNode
from apps.iks.models import IksReport, Indicator
from apps.sensors.models import SensorReading

from .africastalking_client import MockAfricasTalkingClient
from .models import Alert, AlertDelivery, AlertRecipient
from .services import approve_alert, bilingual_warning


@override_settings(
    MUZAGUARD_DEVICE_API_KEY="test-device-key",
    FORECASTING_RATE_WINDOW_MINUTES=60,
    FORECASTING_RATE_MODERATE_CM_PER_MIN=0.2,
    FORECASTING_RATE_HIGH_CM_PER_MIN=0.5,
    FORECASTING_EXPECTED_INTERVAL_MINUTES=15,
    IKS_CORROBORATION_MIN_REPORTS=2,
    IKS_CORROBORATION_MIN_CONFIDENCE=3,
)
class PendingAlertAndLatencyTests(APITestCase):
    def setUp(self):
        self.rescue = get_user_model().objects.create_user(
            username="latency_rescue", password="Pass12345!"
        )
        Profile.objects.update_or_create(
            user=self.rescue, defaults={"role": Profile.ROLE_RESCUE_COORDINATOR}
        )
        AlertRecipient.objects.create(
            name="Primary",
            phone_number="+263771111111",
            role=AlertRecipient.ROLE_PRIMARY,
            ward="ward_1",
        )

    def _post(self, device_id, recorded_at, water):
        return self.client.post(
            "/api/sensors/readings/",
            {
                "device_id": device_id,
                "location": {"lat": -16.123, "lng": 31.456},
                "water_level_cm": water,
                "rainfall_mm": 0,
                "soil_moisture_pct": 40,
                "battery_voltage": 4.1,
                "is_simulated": True,
                "data_quality_flags": {},
                "recorded_at": recorded_at.isoformat(),
            },
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
        )

    def _high_pair(self, device_id, end=None):
        end = end or timezone.now()
        first = self._post(device_id, end - timedelta(minutes=1), 26.0)
        second = self._post(device_id, end, 28.0)
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        return second

    def test_moderate_wording_does_not_blame_rain(self):
        _shona, english, _default = bilingual_warning("ESP32-STATION-01", risk_level="moderate")
        self.assertNotIn("heavy rain", english.lower())
        self.assertNotIn("due to", english.lower())
        self.assertNotIn("kunaya", _shona.lower())

    def test_danger_line_sends_one_emergency_without_approval(self):
        with patch("apps.alerts.services.AfricasTalkingClient") as client_class:
            client_class.return_value.send_sms.return_value = {"sandbox_message_id": "AT-AUTO"}
            self._high_pair("NODE-A")
            self.assertTrue(client_class.return_value.send_sms.called)

        alerts = list(Alert.objects.filter(device_id="NODE-A"))
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].status, Alert.STATUS_SENT)
        self.assertEqual(alerts[0].risk_level, "emergency")
        self.assertEqual(alerts[0].forecast_status, Alert.FORECAST_RATE)

    def test_another_high_reading_does_not_duplicate_the_pending_alert(self):
        end = timezone.now() - timedelta(minutes=15)
        self._high_pair("NODE-B", end)
        later = self._post("NODE-B", end + timedelta(minutes=15), 50.0)
        self.assertEqual(later.status_code, status.HTTP_201_CREATED)

        self.assertEqual(Alert.objects.filter(device_id="NODE-B").count(), 1)
        self.assertEqual(Alert.objects.get(device_id="NODE-B").status, Alert.STATUS_SENT)

    def test_a_new_rise_after_normal_sends_a_second_alert(self):
        from apps.alerts.services import clear_station

        start = timezone.now() - timedelta(minutes=30)
        with patch("apps.alerts.services.AfricasTalkingClient", return_value=MockAfricasTalkingClient()):
            self._high_pair("NODE-C", start)
            self.assertEqual(Alert.objects.filter(device_id="NODE-C").count(), 1)
            clear_station("NODE-C", self.rescue)
            Alert.objects.filter(device_id="NODE-C").update(
                created_at=timezone.now() - timedelta(minutes=31)
            )
            flat_end = timezone.now() - timedelta(minutes=5)
            self._post("NODE-C", flat_end - timedelta(minutes=2), 8.0)
            self._post("NODE-C", flat_end - timedelta(minutes=1), 8.0)
            self._post("NODE-C", flat_end, 8.0)
            self._post("NODE-C", timezone.now() - timedelta(seconds=30), 26.0)
            self._post("NODE-C", timezone.now(), 27.0)
        self.assertEqual(Alert.objects.filter(device_id="NODE-C").count(), 2)

    def test_flat_readings_and_reports_do_not_queue_an_alert(self):
        indicator = Indicator.objects.get(code="R1")
        MonitoringNode.objects.create(device_id="NODE-FLAT", name="NODE-FLAT", ward="ward_1")
        now = timezone.now()
        for confidence in (4, 5):
            IksReport.objects.create(
                indicator=indicator,
                source=IksReport.SOURCE_WHATSAPP,
                location=Point(31.05, -16.40, srid=4326),
                reported_at=now,
                confidence=confidence,
                ward="ward_1",
            )
        end = timezone.now()
        self._post("NODE-FLAT", end - timedelta(minutes=15), 12.0)
        self._post("NODE-FLAT", end, 12.0)

        self.assertEqual(Alert.objects.filter(device_id="NODE-FLAT").count(), 0)
        assessment = RiskAssessment.objects.filter(device_id="NODE-FLAT").order_by("-pk").first()
        self.assertEqual(assessment.risk_level, "normal")
        self.assertFalse(assessment.corroboration_applied)
        self.assertEqual(assessment.corroboration_status, "none")

    def test_reports_without_a_sensor_do_not_queue_an_alert(self):
        indicator = Indicator.objects.get(code="R1")
        IksReport.objects.create(
            indicator=indicator,
            source=IksReport.SOURCE_USSD,
            location=Point(31.05, -16.40, srid=4326),
            reported_at=timezone.now(),
            confidence=5,
        )
        IksReport.objects.create(
            indicator=indicator,
            source=IksReport.SOURCE_FOCAL_PERSON,
            location=Point(31.05, -16.40, srid=4326),
            reported_at=timezone.now(),
            confidence=5,
        )
        self.assertEqual(Alert.objects.count(), 0)
        self.assertEqual(SensorReading.objects.count(), 0)

    def test_timestamps_cover_receipt_assessment_queue_approval_and_provider_acceptance(self):
        before = timezone.now()
        self._high_pair("NODE-TIME")
        reading = SensorReading.objects.filter(device_id="NODE-TIME").order_by("-recorded_at").first()
        assessment = RiskAssessment.objects.filter(reading=reading).get()
        alert = Alert.objects.get(device_id="NODE-TIME")

        self.assertIsNotNone(reading.created_at)
        self.assertGreaterEqual(reading.created_at, before)
        self.assertEqual(assessment.reading_received_at, reading.created_at)
        self.assertGreaterEqual(assessment.created_at, reading.created_at)
        self.assertIsNotNone(alert.queued_at)
        self.assertGreaterEqual(alert.queued_at, assessment.created_at)
        self.assertEqual(alert.reading_received_at, reading.created_at)
        self.assertEqual(alert.assessment_created_at, assessment.created_at)
        self.assertEqual(alert.assessment_id, assessment.pk)

        approved = alert
        approved.refresh_from_db()
        self.assertIsNotNone(approved.approved_at)
        delivery = AlertDelivery.objects.filter(alert=approved, status=AlertDelivery.STATUS_SENT).get()
        self.assertIsNotNone(delivery.created_at)
        self.assertIsNotNone(delivery.accepted_at)
        self.assertGreaterEqual(delivery.accepted_at, approved.approved_at)

        token = RefreshToken.for_user(self.rescue).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        exported = self.client.get("/api/alerts/latency-trials.csv?device_id=NODE-TIME")
        self.assertEqual(exported.status_code, status.HTTP_200_OK)
        rows = list(csv.DictReader(StringIO(exported.content.decode())))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["approved_by"], "")
        self.assertTrue(row["reading_received_at"])
        self.assertTrue(row["assessment_created_at"])
        self.assertTrue(row["alert_queued_at"])
        self.assertTrue(row["approved_at"])
        self.assertTrue(row["delivery_created_at"])
        self.assertTrue(row["delivery_accepted_at"])
        self.assertNotEqual(row["seconds_reading_to_assessment"], "")
        self.assertNotEqual(row["seconds_approval_to_provider_acceptance"], "")

        detail = self.client.get(f"/api/alerts/{approved.pk}/")
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertFalse(detail.data["approved_by_username"])
        self.assertIsNotNone(detail.data["reading_received_at"])
        self.assertIsNotNone(detail.data["assessment_created_at"])
        self.assertIsNotNone(detail.data["queued_at"])
        self.assertIsNotNone(detail.data["approved_at"])
