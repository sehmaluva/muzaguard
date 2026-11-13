from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.alerts.models import Alert
from apps.core.models import Profile
from apps.iks.models import IksReport, Indicator
from apps.monitoring.models import MonitoringNode
from apps.sensors.models import SensorReading

from .decision import assess_flood_risk
from .fallback import rate_of_rise_assessment


RULE_SETTINGS = dict(
    FORECASTING_RATE_WINDOW_MINUTES=60,
    FORECASTING_RATE_MODERATE_CM_PER_MIN=0.2,
    FORECASTING_RATE_HIGH_CM_PER_MIN=0.5,
    FORECASTING_EXPECTED_INTERVAL_MINUTES=15,
    FORECASTING_GAP_TOLERANCE=1.5,
    IKS_CORROBORATION_HOURS=12,
    IKS_CORROBORATION_MIN_REPORTS=2,
    IKS_CORROBORATION_MIN_CONFIDENCE=3,
)


@override_settings(**RULE_SETTINGS)
class ForecastingTests(APITestCase):
    def _reading(self, device_id, recorded_at, water, rainfall=10.0, soil=60.0, flags=None):
        return SensorReading.objects.create(
            device_id=device_id,
            location=Point(31.456, -16.123, srid=4326),
            water_level_cm=water,
            rainfall_mm=rainfall,
            soil_moisture_pct=soil,
            data_quality_flags=flags or {},
            recorded_at=recorded_at,
        )

    def _link(self, device_id, ward="ward_1"):
        MonitoringNode.objects.update_or_create(
            device_id=device_id,
            defaults={"name": device_id, "ward": ward, "is_simulated": False},
        )

    def _reports(self, count, confidence=4, ward="ward_1"):
        indicator = Indicator.objects.get(code="R1")
        now = timezone.now()
        created = []
        for index in range(count):
            report = IksReport(
                indicator=indicator,
                source=IksReport.SOURCE_USSD,
                location=Point(31.05, -16.40, srid=4326),
                reported_at=now - timedelta(minutes=index + 1),
                confidence=confidence,
                ward=ward,
            )
            phone = f"+26377002{index:04d}"
            from apps.alerts.models import AlertRecipient
            from apps.alerts.registration import ROLE_HEAD

            person = AlertRecipient(
                name=f"Head {index}",
                community_role=ROLE_HEAD,
                ward=ward,
                is_active=True,
                registration_status=AlertRecipient.STATUS_COMPLETE,
            )
            person.set_phone(phone)
            person.save()
            report.set_reporter_phone(phone)
            report.save()
            created.append(report)
        return created

    def test_rate_of_rise_is_the_only_decision_status(self):
        base = timezone.now() - timedelta(minutes=10)
        for index, water in enumerate((55.0, 58.0, 62.0)):
            self._reading("RATE-STATUS", base + timedelta(minutes=index * 5), water)

        assessment = assess_flood_risk("RATE-STATUS")

        self.assertEqual(assessment.status, "three_check")
        self.assertEqual(assessment.risk_level, "emergency")
        self.assertEqual(len(assessment.based_on_reading_ids), 3)
        self.assertNotIn("ml_prediction", assessment.to_dict().values())

    def test_sparse_water_levels_still_use_the_rate_rule(self):
        base = timezone.now() - timedelta(minutes=10)
        for offset, water in ((0, 10.0), (5, 30.0), (10, 60.0)):
            self._reading(
                "FALLBACK-001",
                base + timedelta(minutes=offset),
                water,
                rainfall=None,
                soil=None,
                flags={"water_level_valid": False},
            )

        assessment = assess_flood_risk("FALLBACK-001")

        self.assertEqual(assessment.status, "three_check")
        self.assertEqual(assessment.sensor_risk_level, "emergency")
        self.assertEqual(assessment.risk_level, "emergency")

    def test_no_readings_return_unknown(self):
        assessment = assess_flood_risk("MISSING-001")

        self.assertEqual(assessment.status, "unknown")
        self.assertEqual(assessment.risk_level, "normal")
        self.assertEqual(assessment.confidence, 0.6)
        self.assertEqual(assessment.based_on_reading_ids, [])
        self.assertEqual(assessment.corroboration_status, "none")

    def test_rate_of_rise_uses_configured_thresholds(self):
        base = timezone.now() - timedelta(minutes=5)
        readings = [
            self._reading("RATE-001", base, 10.0),
            self._reading("RATE-001", base + timedelta(minutes=5), 11.5),
        ]

        self.assertEqual(rate_of_rise_assessment(readings).risk_level, "moderate")

    def test_rate_window_ignores_readings_outside_the_time_window(self):
        latest = timezone.now()
        self._reading("WIN", latest - timedelta(minutes=50), 0.0)
        self._reading("WIN", latest - timedelta(minutes=20), 10.0)
        self._reading("WIN", latest, 13.0)

        with override_settings(FORECASTING_RATE_WINDOW_MINUTES=30):
            assessment = assess_flood_risk("WIN")

        self.assertAlmostEqual(assessment.rate_cm_per_min, 0.15, places=5)
        self.assertEqual(assessment.sensor_risk_level, "watch")
        self.assertIn(SensorReading.objects.get(device_id="WIN", water_level_cm=0.0).pk, assessment.based_on_reading_ids)

    def test_hourly_pair_uses_elapsed_time_not_a_five_minute_slot(self):
        latest = timezone.now()
        self._reading("HOUR", latest - timedelta(minutes=60), 10.0)
        self._reading("HOUR", latest, 22.0)

        with override_settings(
            FORECASTING_RATE_WINDOW_MINUTES=60,
            FORECASTING_EXPECTED_INTERVAL_MINUTES=60,
        ):
            assessment = assess_flood_risk("HOUR")

        self.assertAlmostEqual(assessment.rate_cm_per_min, 0.2, places=5)
        self.assertEqual(assessment.sensor_risk_level, "normal")
        self.assertEqual(assessment.risk_level, "normal")

    def test_late_hourly_reading_still_forms_a_pair(self):
        latest = timezone.now()
        self._reading("LATE", latest - timedelta(minutes=70), 10.0)
        self._reading("LATE", latest, 17.0)

        assessment = assess_flood_risk("LATE")

        self.assertAlmostEqual(assessment.rate_cm_per_min, 7 / 70, places=5)
        self.assertEqual(assessment.sensor_risk_level, "normal")

    def test_reading_older_than_twice_the_window_does_not_set_the_rate(self):
        latest = timezone.now()
        self._reading("STALE", latest - timedelta(minutes=130), 10.0)
        self._reading("STALE", latest, 40.0)

        assessment = assess_flood_risk("STALE")

        self.assertEqual(assessment.status, "three_check")
        self.assertAlmostEqual(assessment.rate_cm_per_min, 30 / 130, places=5)
        self.assertEqual(assessment.risk_level, "normal")

    def test_fifteen_minute_spacing_is_not_a_five_minute_gap_penalty(self):
        base = timezone.now() - timedelta(minutes=45)
        readings = [
            self._reading("GAP-15", base + timedelta(minutes=15 * index), water)
            for index, water in enumerate((10.0, 12.0, 14.0, 16.0))
        ]

        with override_settings(FORECASTING_RATE_WINDOW_MINUTES=120):
            result = rate_of_rise_assessment(readings)

        self.assertEqual(result.unexpected_gap_count, 0)
        self.assertEqual(result.confidence, 1.0)
        self.assertAlmostEqual(result.rate_cm_per_min, 6 / 45, places=5)

    def test_a_real_hole_still_lowers_sampling_confidence_without_changing_the_level(self):
        latest = timezone.now()
        readings = [
            self._reading("HOLE", latest - timedelta(minutes=60), 10.0),
            self._reading("HOLE", latest, 22.0),
        ]

        with override_settings(
            FORECASTING_RATE_WINDOW_MINUTES=120,
            FORECASTING_EXPECTED_INTERVAL_MINUTES=15,
            FORECASTING_GAP_TOLERANCE=1.5,
        ):
            result = rate_of_rise_assessment(readings)

        self.assertEqual(result.unexpected_gap_count, 1)
        self.assertAlmostEqual(result.confidence, 0.9, places=5)
        self.assertEqual(result.risk_level, "moderate")

    def test_agreeing_reports_raise_a_rising_normal_level_to_moderate(self):
        latest = timezone.now()
        self._link("RAISE-N")
        self._reading("RAISE-N", latest - timedelta(minutes=30), 10.0)
        self._reading("RAISE-N", latest, 13.0)
        reports = self._reports(2, confidence=4)

        assessment = assess_flood_risk("RAISE-N")

        self.assertEqual(assessment.sensor_risk_level, "normal")
        self.assertAlmostEqual(assessment.rate_cm_per_min, 0.1, places=5)
        self.assertEqual(assessment.risk_level, "watch")
        self.assertEqual(assessment.corroboration_status, "noted")
        self.assertTrue(assessment.corroboration_applied)
        self.assertEqual(assessment.contributing_report_ids, [report.pk for report in reports])

    def test_agreeing_reports_raise_moderate_to_high(self):
        latest = timezone.now()
        self._link("RAISE-M")
        self._reading("RAISE-M", latest - timedelta(minutes=30), 10.0)
        self._reading("RAISE-M", latest, 19.0)
        self._reports(2, confidence=3)

        assessment = assess_flood_risk("RAISE-M")

        self.assertEqual(assessment.sensor_risk_level, "normal")
        self.assertEqual(assessment.risk_level, "watch")
        self.assertEqual(assessment.corroboration_status, "noted")
        self.assertTrue(assessment.corroboration_applied)

    def test_high_stays_high_when_reports_agree(self):
        latest = timezone.now()
        self._link("STAY")
        self._reading("STAY", latest - timedelta(minutes=10), 10.0)
        self._reading("STAY", latest, 25.0)
        self._reports(2)

        assessment = assess_flood_risk("STAY")

        self.assertEqual(assessment.sensor_risk_level, "normal")
        self.assertEqual(assessment.risk_level, "watch")
        self.assertTrue(assessment.corroboration_applied)
        self.assertEqual(assessment.corroboration_status, "noted")

    def test_flat_sensor_is_not_raised_by_agreeing_reports(self):
        latest = timezone.now()
        self._link("FLAT")
        self._reading("FLAT", latest - timedelta(minutes=30), 10.0)
        self._reading("FLAT", latest, 10.0)
        self._reports(3, confidence=5)

        assessment = assess_flood_risk("FLAT")

        self.assertEqual(assessment.sensor_risk_level, "normal")
        self.assertEqual(assessment.risk_level, "watch")
        self.assertTrue(assessment.corroboration_applied)
        self.assertEqual(assessment.corroboration_status, "noted")
        self.assertEqual(Alert.objects.filter(device_id="FLAT").count(), 0)

    def test_reports_alone_never_create_an_alert(self):
        self._link("REPORTS-ONLY")
        self._reports(3, confidence=5)

        assessment = assess_flood_risk("REPORTS-ONLY")

        self.assertEqual(assessment.risk_level, "watch")
        self.assertEqual(assessment.corroboration_status, "noted")
        self.assertTrue(assessment.corroboration_applied)
        self.assertEqual(Alert.objects.count(), 0)

    def test_too_few_reports_do_not_raise_a_rising_trend(self):
        latest = timezone.now()
        self._link("ONE")
        self._reading("ONE", latest - timedelta(minutes=30), 10.0)
        self._reading("ONE", latest, 13.0)
        self._reports(1, confidence=5)

        assessment = assess_flood_risk("ONE")

        self.assertEqual(assessment.risk_level, "watch")
        self.assertEqual(assessment.corroboration_status, "noted")
        self.assertTrue(assessment.corroboration_applied)

    def test_assessment_endpoint_requires_authentication(self):
        response = self.client.get(reverse("forecasting:assessment", args=["API-001"]))

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_assessment_endpoint_accepts_viewer_token(self):
        user = get_user_model().objects.create_user(
            username="forecast_viewer", password="ViewerPassword123!"
        )
        Profile.objects.update_or_create(user=user, defaults={"role": Profile.ROLE_VIEWER})
        refresh = RefreshToken.for_user(user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")

        response = self.client.get(reverse("forecasting:assessment", args=["API-002"]))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "unknown")
        self.assertEqual(response.data["risk_level"], "normal")
        self.assertEqual(response.data["corroboration_status"], "none")

    def test_another_stations_readings_do_not_set_this_rate(self):
        latest = timezone.now()
        self._reading("NODE-A", latest - timedelta(minutes=10), 10.0)
        self._reading("NODE-A", latest, 40.0)
        self._reading("NODE-B", latest - timedelta(minutes=10), 10.0)
        self._reading("NODE-B", latest, 11.0)

        high = assess_flood_risk("NODE-A")
        calm = assess_flood_risk("NODE-B")

        self.assertEqual(high.sensor_risk_level, "normal")
        self.assertEqual(calm.sensor_risk_level, "normal")
        self.assertGreater(high.rate_cm_per_min, calm.rate_cm_per_min)
        self.assertFalse(set(high.based_on_reading_ids) & set(calm.based_on_reading_ids))

    def test_reports_from_another_ward_do_not_raise_this_station(self):
        latest = timezone.now()
        self._link("WARD-A", ward="ward_1")
        self._reading("WARD-A", latest - timedelta(minutes=30), 10.0)
        self._reading("WARD-A", latest, 13.0)
        self._reports(2, confidence=4, ward="other")

        assessment = assess_flood_risk("WARD-A")

        self.assertEqual(assessment.sensor_risk_level, "normal")
        self.assertEqual(assessment.risk_level, "normal")
        self.assertFalse(assessment.corroboration_applied)
        self.assertEqual(assessment.contributing_report_ids, [])

    def test_blank_real_station_uses_chadereka_reports_and_not_another_ward(self):
        latest = timezone.now()
        MonitoringNode.objects.create(device_id="NO-WARD", name="Gauge", ward="", is_simulated=False)
        self._reading("NO-WARD", latest - timedelta(minutes=30), 10.0)
        self._reading("NO-WARD", latest, 20.0)
        self._reports(2, confidence=5, ward="ward_1")

        assessment = assess_flood_risk("NO-WARD")

        self.assertEqual(assessment.sensor_risk_level, "normal")
        self.assertEqual(assessment.risk_level, "watch")
        self.assertTrue(assessment.corroboration_applied)
        self.assertNotIn("not linked to a ward", assessment.corroboration_reason)

        isolated = timezone.now()
        MonitoringNode.objects.create(device_id="OTHER-ONLY", name="Other", ward="other")
        self._reading("OTHER-ONLY", isolated - timedelta(minutes=30), 10.0)
        self._reading("OTHER-ONLY", isolated, 20.0)
        other = assess_flood_risk("OTHER-ONLY")
        self.assertFalse(other.corroboration_applied)
        self.assertEqual(other.risk_level, "normal")
