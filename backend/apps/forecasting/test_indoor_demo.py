from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.alerts.models import Alert, AlertDelivery
from apps.core.models import Profile
from apps.forecasting.models import RiskAssessment
from apps.monitoring.models import MonitoringNode
from apps.sensors.models import SensorReading


def _auth(user):
    token = RefreshToken.for_user(user)
    return {"HTTP_AUTHORIZATION": f"Bearer {token.access_token}"}


@override_settings(MUZAGUARD_DEVICE_API_KEY="test-device-key")
class IndoorDemoTests(APITestCase):
    def setUp(self):
        self.post_url = reverse("sensors:readings")
        User = get_user_model()
        self.admin = User.objects.create_user(username="demo_admin", password="AdminPassword123!")
        Profile.objects.update_or_create(user=self.admin, defaults={"role": Profile.ROLE_ADMIN})
        self.coord = User.objects.create_user(username="demo_coord", password="CoordPassword123!")
        Profile.objects.update_or_create(user=self.coord, defaults={"role": Profile.ROLE_RESCUE_COORDINATOR})

    def _post(self, device_id, level, when=None):
        body = {
            "device_id": device_id,
            "water_level_cm": level,
            "temperature_c": 22.0,
            "humidity_pct": 50.0,
            "data_quality_flags": {
                "water_level_valid": True,
                "rainfall_valid": False,
                "dht_valid": True,
                "gps_fix": False,
            },
        }
        if when is not None:
            body["recorded_at"] = when.isoformat()
        return self.client.post(
            self.post_url,
            body,
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
            HTTP_X_NODE_KEY="",
        )

    def test_field_station_ignores_bucket_level(self):
        MonitoringNode.objects.create(device_id="FIELD-01", indoor_demo=False)
        self.assertEqual(self._post("FIELD-01", 26).status_code, status.HTTP_201_CREATED)
        self.assertEqual(self._post("FIELD-01", 26).status_code, status.HTTP_201_CREATED)
        self.assertFalse(Alert.objects.filter(device_id="FIELD-01").exists())

    def test_two_danger_readings_are_an_emergency(self):
        from apps.alerts.models import AlertRecipient

        MonitoringNode.objects.create(device_id="STATION-01", name="Station", ward="ward_1")
        AlertRecipient.objects.create(
            name="Resident",
            phone_number="+263771231231",
            role=AlertRecipient.ROLE_COMMUNITY,
            ward="ward_1",
        )
        start = timezone.now() - timedelta(minutes=2)
        first = self._post("STATION-01", 26, start)
        second = self._post("STATION-01", 27, start + timedelta(minutes=1))
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.assertEqual(second.data["alert_level"], "emergency")
        alert = Alert.objects.get(device_id="STATION-01")
        self.assertEqual(alert.risk_level, "emergency")
        self.assertIn(alert.status, (Alert.STATUS_SENT, Alert.STATUS_FAILED))
        latest = RiskAssessment.objects.filter(device_id="STATION-01").order_by("-pk").first()
        self.assertNotIn("bucket", latest.explanation.lower())
        self.assertNotIn("indoor", latest.explanation.lower())

    def test_demo_rate_high_stays_high_and_sensor_risk_stays_the_rate(self):
        MonitoringNode.objects.create(device_id="BUCKET-02", indoor_demo=True, is_simulated=True)
        first = self._post("BUCKET-02", 5)
        second = self._post("BUCKET-02", 40)
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        saved = RiskAssessment.objects.filter(device_id="BUCKET-02").order_by("-pk").first()
        self.assertEqual(saved.risk_level, "normal")
        self.assertNotIn("bucket", saved.explanation.lower())
        self.assertFalse(Alert.objects.filter(device_id="BUCKET-02").exists())

    def test_short_demo_window_sees_a_pour_that_the_hour_window_dilutes(self):
        start = timezone.now() - timedelta(minutes=40)
        for device_id, indoor in (("FIELD-SLOW", False), ("BUCKET-SLOW", True)):
            MonitoringNode.objects.create(
                device_id=device_id,
                indoor_demo=indoor,
                demo_rate_window_minutes=2,
                is_simulated=True,
            )
            self.assertEqual(self._post(device_id, 8, start).status_code, status.HTTP_201_CREATED)
            self.assertEqual(
                self._post(device_id, 8, timezone.now() - timedelta(seconds=30)).status_code,
                status.HTTP_201_CREATED,
            )
            response = self._post(device_id, 12, timezone.now())
            self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        field = RiskAssessment.objects.filter(device_id="FIELD-SLOW").order_by("-pk").first()
        demo = RiskAssessment.objects.filter(device_id="BUCKET-SLOW").order_by("-pk").first()
        self.assertEqual(field.sensor_risk_level, "normal")
        self.assertEqual(field.risk_level, "normal")
        self.assertEqual(demo.sensor_risk_level, "normal")
        self.assertEqual(demo.risk_level, "normal")
        self.assertNotIn("bucket", demo.explanation.lower())

    def test_increasing_posts_are_the_rising_chart_line(self):
        MonitoringNode.objects.create(device_id="BUCKET-RISE", indoor_demo=True, is_simulated=True)
        start = timezone.now() - timedelta(minutes=2)
        levels = [6, 11, 16, 22]
        for index, level in enumerate(levels):
            response = self._post("BUCKET-RISE", level, start + timedelta(seconds=30 * index))
            self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        history = self.client.get(
            self.post_url + "?device_id=BUCKET-RISE&page_size=20",
            **_auth(self.admin),
        )
        self.assertEqual(history.status_code, status.HTTP_200_OK, history.data)
        plotted = [row["water_level_cm"] for row in reversed(history.data["results"])]
        self.assertEqual(plotted, levels)
        self.assertTrue(all(later > earlier for earlier, later in zip(plotted, plotted[1:])))

    def test_only_an_admin_can_set_the_demo_profile(self):
        MonitoringNode.objects.create(device_id="BUCKET-03")
        url = reverse("monitoring:node-detail", args=["BUCKET-03"])
        denied = self.client.patch(url, {"indoor_demo": True}, format="json", **_auth(self.coord))
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        allowed = self.client.patch(
            url,
            {"indoor_demo": True, "demo_height_cm": 30, "demo_watch_cm": 10, "demo_danger_cm": 5},
            format="json",
            **_auth(self.admin),
        )
        self.assertEqual(allowed.status_code, status.HTTP_200_OK, allowed.data)
        self.assertTrue(allowed.data["indoor_demo"])
        node = MonitoringNode.objects.get(device_id="BUCKET-03")
        self.assertTrue(node.indoor_demo)
        self.assertFalse(node.is_simulated)
        self.assertEqual(SensorReading.objects.filter(device_id="BUCKET-03").count(), 0)
