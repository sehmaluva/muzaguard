from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Profile
from apps.sensors.models import SensorReading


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
