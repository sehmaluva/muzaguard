from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.alerts.models import Alert
from apps.core.models import Profile
from apps.forecasting.models import RiskAssessment
from apps.sensors.models import SensorReading
from apps.sensors.serializers import RECORDED_AT_MAX_FUTURE_SKEW


@override_settings(MUZAGUARD_DEVICE_API_KEY="test-device-key")
class SensorReadingAPITests(APITestCase):
    def setUp(self):
        self.post_url = reverse("sensors:readings")
        self.latest_url = reverse("sensors:readings-latest")
        self.user = get_user_model().objects.create_user(
            username="sensor_viewer", password="ViewerPassword123!"
        )
        Profile.objects.update_or_create(
            user=self.user, defaults={"role": Profile.ROLE_VIEWER}
        )
        self.payload = {
            "device_id": "ESP32-001",
            "location": {"lat": -16.123, "lng": 31.456},
            "water_level_cm": 42.5,
            "rainfall_mm": 12.3,
            "soil_moisture_pct": 67.8,
            "battery_voltage": 4.91,
            "is_simulated": True,
            "data_quality_flags": {"water_level_valid": True},
            "recorded_at": "2026-09-02T10:30:00Z",
        }

    def _authenticate_viewer(self):
        token = RefreshToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")

    def test_post_with_correct_api_key_creates_reading_and_round_trips_location(self):
        response = self.client.post(
            self.post_url,
            self.payload,
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["location"], self.payload["location"])
        reading = SensorReading.objects.get()
        self.assertEqual(reading.location, Point(31.456, -16.123, srid=4326))

    def test_post_requires_api_key(self):
        response = self.client.post(self.post_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_post_rejects_incorrect_api_key(self):
        response = self.client.post(
            self.post_url,
            self.payload,
            format="json",
            HTTP_X_DEVICE_API_KEY="wrong-key",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_post_rejects_invalid_sensor_data(self):
        payload = {**self.payload, "location": {"lat": 99, "lng": 31}}
        response = self.client.post(
            self.post_url,
            payload,
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_get_requires_jwt(self):
        response = self.client.get(self.post_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_get_returns_authenticated_sensor_data_and_filters(self):
        SensorReading.objects.create(
            **{
                **self.payload,
                "location": Point(31.456, -16.123, srid=4326),
            }
        )
        self._authenticate_viewer()
        response = self.client.get(self.post_url, {"device_id": "ESP32-001"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["device_id"], "ESP32-001")

    def test_latest_returns_newest_reading_per_device(self):
        base_time = timezone.now()
        for device_id in ("ESP32-001", "ESP32-002"):
            for offset, water_level in ((2, 10.0), (1, 20.0)):
                SensorReading.objects.create(
                    device_id=device_id,
                    location=Point(31.456, -16.123, srid=4326),
                    water_level_cm=water_level,
                    recorded_at=base_time - timedelta(minutes=offset),
                )
        self._authenticate_viewer()
        response = self.client.get(self.latest_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)
        self.assertEqual(
            {item["device_id"]: item["water_level_cm"] for item in response.data},
            {"ESP32-001": 20.0, "ESP32-002": 20.0},
        )

    def _post_reading(self, payload):
        return self.client.post(
            self.post_url,
            payload,
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
        )

    def test_post_without_recorded_at_is_accepted_and_stamped(self):
        # Same shape the ESP32 sketch sends before NTP has synced, including
        # the X-Device-API-Key header and the field names in that payload.
        payload = {
            "device_id": "ESP32-STATION-01",
            "location": {"lat": -16.123456, "lng": 31.456789},
            "water_level_cm": 35.0,
            "rainfall_mm": 0.0,
            "temperature_c": 26.5,
            "humidity_pct": 65.0,
            "soil_moisture_pct": 55.0,
            "battery_voltage": 4.15,
            "is_simulated": False,
            "data_quality_flags": {
                "water_level_valid": True,
                "rainfall_valid": True,
                "soil_moisture_valid": True,
                "dht_valid": True,
                "gps_fix": True,
                "satellites": 7,
                "rain_detected": False,
                "buzzer_active": False,
            },
        }
        before = timezone.now()
        response = self._post_reading(payload)
        after = timezone.now()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        reading = SensorReading.objects.get(device_id="ESP32-STATION-01")
        self.assertGreaterEqual(reading.recorded_at, before)
        self.assertLessEqual(reading.recorded_at, after)
        self.assertEqual(parse_datetime(response.data["recorded_at"]), reading.recorded_at)
        self.assertEqual(reading.temperature_c, 26.5)
        self.assertEqual(reading.humidity_pct, 65.0)
        self.assertFalse(reading.is_simulated)
        self.assertEqual(reading.data_quality_flags["satellites"], 7)

    def test_post_with_null_recorded_at_is_stamped(self):
        payload = {**self.payload, "device_id": "ESP32-NULL-TIME", "recorded_at": None}
        before = timezone.now()
        response = self._post_reading(payload)
        after = timezone.now()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        reading = SensorReading.objects.get(device_id="ESP32-NULL-TIME")
        self.assertGreaterEqual(reading.recorded_at, before)
        self.assertLessEqual(reading.recorded_at, after)

    def test_post_with_valid_recorded_at_keeps_supplied_timestamp(self):
        # A couple of minutes ahead is still a valid device clock. It must be
        # stored as sent, not replaced by the server arrival time.
        supplied = (timezone.now() + timedelta(minutes=2)).replace(microsecond=0)
        payload = {**self.payload, "device_id": "ESP32-SUPPLIED", "recorded_at": supplied.isoformat()}
        response = self._post_reading(payload)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        reading = SensorReading.objects.get(device_id="ESP32-SUPPLIED")
        self.assertEqual(reading.recorded_at, supplied)
        self.assertEqual(parse_datetime(response.data["recorded_at"]), supplied)

    def test_post_rejects_recorded_at_far_in_the_future(self):
        supplied = timezone.now() + RECORDED_AT_MAX_FUTURE_SKEW + timedelta(minutes=1)
        payload = {**self.payload, "device_id": "ESP32-FUTURE", "recorded_at": supplied.isoformat()}
        response = self._post_reading(payload)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("recorded_at", response.data)
        self.assertFalse(SensorReading.objects.filter(device_id="ESP32-FUTURE").exists())

    @override_settings(
        FORECASTING_RATE_WINDOW_MINUTES=60,
        FORECASTING_RATE_MODERATE_CM_PER_MIN=0.2,
        FORECASTING_RATE_HIGH_CM_PER_MIN=0.5,
        FORECASTING_EXPECTED_INTERVAL_MINUTES=15,
    )
    def test_server_stamped_readings_keep_rate_of_rise(self):
        start = timezone.now().replace(microsecond=0)
        cases = (
            ("ESP32-STAMP-HIGH", 10.0, 20.0, "high", 10.0 / 15.0),
            ("ESP32-STAMP-MOD", 10.0, 14.0, "moderate", 4.0 / 15.0),
        )
        for device_id, first_level, second_level, expected_level, expected_rate in cases:
            payload = {
                key: value for key, value in self.payload.items() if key != "recorded_at"
            }
            payload["device_id"] = device_id
            for moment, water in (
                (start, first_level),
                (start + timedelta(minutes=15), second_level),
            ):
                payload["water_level_cm"] = water
                with patch("apps.sensors.serializers.timezone.now", return_value=moment):
                    response = self._post_reading(payload)
                self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)

            readings = list(
                SensorReading.objects.filter(device_id=device_id).order_by("recorded_at")
            )
            self.assertEqual(
                [reading.recorded_at for reading in readings],
                [start, start + timedelta(minutes=15)],
            )
            assessment = RiskAssessment.objects.filter(device_id=device_id).order_by("-pk").first()
            self.assertEqual(assessment.sensor_risk_level, expected_level)
            self.assertEqual(assessment.risk_level, expected_level)
            self.assertAlmostEqual(assessment.rate_cm_per_min, expected_rate, places=4)
            self.assertAlmostEqual(assessment.elapsed_minutes, 15.0, places=4)
            self.assertEqual(assessment.window_minutes, 60.0)
            self.assertTrue(
                Alert.objects.filter(device_id=device_id, risk_level=expected_level).exists()
            )
