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

    def test_malvin_sketch_payload_is_accepted_without_rain_or_timestamp(self):
        payload = {
            "device_id": "ESP32-STATION-01",
            "water_level_cm": 36.2,
            "temperature_c": 23.4,
            "humidity_pct": 61.0,
            "data_quality_flags": {
                "water_level_valid": True,
                "rainfall_valid": False,
                "dht_valid": True,
                "gps_fix": False,
                "gps_fix_stale": False,
                "satellites": 0,
                "rain_detected": False,
                "buzzer_active": False,
            },
        }
        response = self._post_reading(payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        reading = SensorReading.objects.get(device_id="ESP32-STATION-01")
        self.assertEqual(reading.water_level_cm, 36.2)
        self.assertIsNone(reading.rainfall_mm)
        self.assertIsNotNone(reading.recorded_at)
        self.assertIsNone(reading.location)
        self.assertEqual(reading.gps_status, SensorReading.GPS_NO_FIX)
        self.assertEqual(reading.temperature_c, 23.4)
        self.assertEqual(reading.humidity_pct, 61.0)
        self.assertFalse(reading.rain_detected)

        missed = {
            "device_id": "ESP32-STATION-01",
            "water_level_cm": None,
            "temperature_c": 23.1,
            "humidity_pct": 60.0,
            "data_quality_flags": {
                "water_level_valid": False,
                "rainfall_valid": False,
                "dht_valid": True,
                "gps_fix": False,
                "gps_fix_stale": False,
                "satellites": 0,
                "rain_detected": False,
                "buzzer_active": False,
            },
        }
        missed_response = self._post_reading(missed)
        self.assertEqual(missed_response.status_code, status.HTTP_201_CREATED, missed_response.data)
        echo = SensorReading.objects.filter(device_id="ESP32-STATION-01").order_by("-pk").first()
        self.assertIsNone(echo.water_level_cm)
        self.assertIsNone(echo.rainfall_mm)

    def test_two_second_posts_are_accepted(self):
        payload = {
            "device_id": "ESP32-STATION-01",
            "water_level_cm": 9.0,
            "temperature_c": 23.0,
            "humidity_pct": 55.0,
            "data_quality_flags": {
                "water_level_valid": True,
                "rainfall_valid": False,
                "gps_fix": False,
            },
        }
        for level in (9.0, 10.5, 12.0):
            body = {**payload, "water_level_cm": level}
            response = self.client.post(
                self.post_url,
                body,
                format="json",
                HTTP_X_DEVICE_API_KEY="test-device-key",
                HTTP_X_NODE_KEY="",
            )
            self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(SensorReading.objects.filter(device_id="ESP32-STATION-01").count(), 3)

    def test_user_sketch_accepts_current_payload_and_optional_new_fields(self):
        current = {
            "device_id": "ESP32-STATION-01",
            "water_level_cm": 10.0,
            "temperature_c": 23.4,
            "humidity_pct": 61.0,
            "data_quality_flags": {
                "water_level_valid": True,
                "rainfall_valid": False,
                "dht_valid": True,
                "gps_fix": False,
                "gps_fix_stale": False,
                "satellites": 0,
            },
        }
        bare = self.client.post(
            self.post_url,
            current,
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
            HTTP_X_NODE_KEY="",
        )
        self.assertEqual(bare.status_code, status.HTTP_201_CREATED, bare.data)
        stored = SensorReading.objects.get(pk=bare.data["id"])
        self.assertIsNone(stored.rainfall_mm)
        self.assertIsNone(stored.rain_detected)
        self.assertIsNone(stored.buzzer_active)
        self.assertIsNotNone(stored.recorded_at)
        self.assertNotIn("recorded_at", current)
        self.assertNotIn("rainfall_mm", current)

        flagged = {
            **current,
            "water_level_cm": 22.0,
            "data_quality_flags": {
                **current["data_quality_flags"],
                "rain_detected": True,
                "buzzer_active": True,
            },
        }
        with_flags = self.client.post(
            self.post_url,
            flagged,
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
            HTTP_X_NODE_KEY="",
        )
        self.assertEqual(with_flags.status_code, status.HTTP_201_CREATED, with_flags.data)
        wet = SensorReading.objects.get(pk=with_flags.data["id"])
        self.assertTrue(wet.rain_detected)
        self.assertTrue(wet.buzzer_active)
        self.assertIsNone(wet.rainfall_mm)

        named = {
            **current,
            "water_level_cm": 25.0,
            "buzzer_active": False,
            "data_quality_flags": {**current["data_quality_flags"], "rain_state": "wet"},
        }
        with_names = self.client.post(
            self.post_url,
            named,
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
            HTTP_X_NODE_KEY="",
        )
        self.assertEqual(with_names.status_code, status.HTTP_201_CREATED, with_names.data)
        mixed = SensorReading.objects.get(pk=with_names.data["id"])
        self.assertTrue(mixed.rain_detected)
        self.assertFalse(mixed.buzzer_active)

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

    def test_server_stamped_readings_keep_their_timestamps(self):
        start = timezone.now().replace(microsecond=0)
        gap = timedelta(minutes=1)
        payload = {key: value for key, value in self.payload.items() if key != "recorded_at"}
        payload["device_id"] = "ESP32-STAMP"
        for moment, water in ((start, 10.0), (start + gap, 10.6)):
            payload["water_level_cm"] = water
            with patch("apps.sensors.serializers.timezone.now", return_value=moment):
                response = self._post_reading(payload)
            self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
            self.assertEqual(response.data["alert_level"], "normal")
        readings = list(SensorReading.objects.filter(device_id="ESP32-STAMP").order_by("recorded_at"))
        self.assertEqual([reading.recorded_at for reading in readings], [start, start + gap])
        assessment = RiskAssessment.objects.filter(device_id="ESP32-STAMP").order_by("-pk").first()
        self.assertEqual(assessment.risk_level, "normal")
        self.assertFalse(Alert.objects.filter(device_id="ESP32-STAMP").exists())

    def test_missing_gps_stores_no_point(self):
        payload = {key: value for key, value in self.payload.items() if key != "location"}
        payload["device_id"] = "ESP32-NO-GPS"
        payload["data_quality_flags"] = {"gps_fix": False}
        response = self._post_reading(payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        reading = SensorReading.objects.get(device_id="ESP32-NO-GPS")
        self.assertIsNone(reading.location)
        self.assertEqual(reading.gps_status, SensorReading.GPS_NO_FIX)
        self.assertIsNone(response.data["location"])

    def test_false_fix_drops_placeholder_coordinates(self):
        payload = {
            **self.payload,
            "device_id": "ESP32-PLACEHOLDER",
            "location": {"lat": -16.123456, "lng": 31.456789},
            "data_quality_flags": {"gps_fix": False, "satellites": 0},
        }
        response = self._post_reading(payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        reading = SensorReading.objects.get(device_id="ESP32-PLACEHOLDER")
        self.assertIsNone(reading.location)
        self.assertEqual(reading.gps_status, SensorReading.GPS_NO_FIX)

    def test_null_island_is_rejected(self):
        payload = {**self.payload, "device_id": "ESP32-ZERO", "location": {"lat": 0, "lng": 0}}
        response = self._post_reading(payload)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(SensorReading.objects.filter(device_id="ESP32-ZERO").exists())

    def test_fresh_fix_keeps_coordinates_and_age(self):
        payload = {
            **self.payload,
            "device_id": "ESP32-FIX",
            "location": {"lat": -16.35, "lng": 31.15},
            "data_quality_flags": {"gps_fix": True, "gps_fix_age_ms": 1000, "satellites": 8},
        }
        response = self._post_reading(payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        reading = SensorReading.objects.get(device_id="ESP32-FIX")
        self.assertEqual(reading.gps_status, SensorReading.GPS_FIX)
        self.assertEqual(reading.gps_satellite_count, 8)
        self.assertEqual(reading.location.y, -16.35)
        self.assertIsNotNone(reading.gps_fix_at)
        self.assertFalse(reading.is_simulated)

    def test_old_fix_is_stored_as_stale(self):
        payload = {
            **self.payload,
            "device_id": "ESP32-STALE-FIX",
            "location": {"lat": -16.36, "lng": 31.16},
            "data_quality_flags": {"gps_fix": True, "gps_fix_age_ms": 30 * 60 * 1000, "satellites": 4},
        }
        response = self._post_reading(payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        reading = SensorReading.objects.get(device_id="ESP32-STALE-FIX")
        self.assertEqual(reading.gps_status, SensorReading.GPS_STALE)
        self.assertIsNotNone(reading.location)

    def test_legacy_row_without_gps_status_stays_unspecified(self):
        reading = SensorReading.objects.create(
            device_id="LEGACY-GAUGE",
            location=Point(31.2, -16.4, srid=4326),
            water_level_cm=12.0,
            recorded_at=timezone.now(),
        )
        self.assertEqual(reading.gps_status, SensorReading.GPS_UNSPECIFIED)
        self._authenticate_viewer()
        response = self.client.get(self.post_url, {"device_id": "LEGACY-GAUGE"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["results"][0]["gps_status"], "unspecified")
        self.assertEqual(response.data["results"][0]["location"]["lat"], -16.4)

    def test_node_key_cannot_post_as_another_station(self):
        from apps.monitoring.identity import hash_node_key
        from apps.monitoring.models import MonitoringNode

        MonitoringNode.objects.create(
            device_id="OWNED-NODE",
            name="OWNED-NODE",
            node_key_hash=hash_node_key("station-secret"),
        )
        owned = {**self.payload, "device_id": "OWNED-NODE"}
        shared_only = self._post_reading(owned)
        self.assertEqual(shared_only.status_code, status.HTTP_403_FORBIDDEN)
        wrong = self.client.post(
            self.post_url,
            owned,
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
            HTTP_X_NODE_KEY="other-secret",
        )
        self.assertEqual(wrong.status_code, status.HTTP_403_FORBIDDEN)
        stolen = self.client.post(
            self.post_url,
            {**self.payload, "device_id": "SOMEONE-ELSE"},
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
            HTTP_X_NODE_KEY="station-secret",
        )
        self.assertEqual(stolen.status_code, status.HTTP_403_FORBIDDEN)
        accepted = self.client.post(
            self.post_url,
            owned,
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
            HTTP_X_NODE_KEY="station-secret",
        )
        self.assertEqual(accepted.status_code, status.HTTP_201_CREATED, accepted.data)
        self.assertFalse(SensorReading.objects.filter(device_id="SOMEONE-ELSE").exists())
        self.assertEqual(SensorReading.objects.filter(device_id="OWNED-NODE").count(), 1)

    def test_payload_cannot_mark_a_real_station_simulated(self):
        payload = {**self.payload, "device_id": "ESP32-REAL", "is_simulated": True}
        response = self._post_reading(payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        reading = SensorReading.objects.get(device_id="ESP32-REAL")
        self.assertFalse(reading.is_simulated)
        self.assertFalse(response.data["is_simulated"])

    def _seed_levels(self, device_id, count):
        start = timezone.now().replace(microsecond=0) - timedelta(minutes=count)
        for index in range(count):
            SensorReading.objects.create(
                device_id=device_id,
                water_level_cm=float(index),
                recorded_at=start + timedelta(minutes=index),
            )
        return start

    def test_max_points_thins_history_and_keeps_both_ends(self):
        self._seed_levels("ESP32-HISTORY", 21)
        self._authenticate_viewer()
        response = self.client.get(
            self.post_url,
            {"device_id": "ESP32-HISTORY", "max_points": 10},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        levels = [item["water_level_cm"] for item in response.data["results"]]
        self.assertEqual(response.data["count"], 10)
        self.assertEqual(len(levels), 10)
        self.assertEqual(levels[0], 20.0)
        self.assertIn(0.0, levels)
        self.assertLess(len(levels), 21)
        self.assertEqual(levels, sorted(levels, reverse=True))

    def test_max_points_respects_since_before_thinning(self):
        start = self._seed_levels("ESP32-SINCE", 21)
        self._authenticate_viewer()
        since = (start + timedelta(minutes=16)).isoformat()
        response = self.client.get(
            self.post_url,
            {"device_id": "ESP32-SINCE", "since": since, "max_points": 10},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        levels = [item["water_level_cm"] for item in response.data["results"]]
        self.assertEqual(levels, [20.0, 19.0, 18.0, 17.0, 16.0])

    def test_invalid_max_points_is_rejected(self):
        self._authenticate_viewer()
        for raw in ("9", "1001", "0", "-3", "abc", "10.5"):
            response = self.client.get(self.post_url, {"max_points": raw})
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, raw)
            self.assertIn("max_points", response.data)

    def test_max_points_bounds_are_accepted(self):
        self._seed_levels("ESP32-BOUNDS", 5)
        self._authenticate_viewer()
        for raw in ("10", "1000"):
            response = self.client.get(
                self.post_url,
                {"device_id": "ESP32-BOUNDS", "max_points": raw},
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK, raw)
            self.assertEqual(response.data["count"], 5)


@override_settings(MUZAGUARD_DEVICE_API_KEY="test-device-key")
class SensorReadingHistoryThinningTests(APITestCase):
    def setUp(self):
        self.url = reverse("sensors:readings")
        self.user = get_user_model().objects.create_user(
            username="history_viewer", password="ViewerPassword123!"
        )
        Profile.objects.update_or_create(
            user=self.user, defaults={"role": Profile.ROLE_VIEWER}
        )
        token = RefreshToken.for_user(self.user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        now = timezone.now()
        SensorReading.objects.bulk_create(
            [
                SensorReading(
                    device_id="ESP32-HIST",
                    location=Point(31.34, -17.29, srid=4326),
                    water_level_cm=float(i % 30),
                    recorded_at=now - timedelta(hours=i),
                )
                for i in range(100)
            ]
        )

    def test_max_points_thins_long_range_and_keeps_newest(self):
        since = (timezone.now() - timedelta(days=30)).isoformat()
        response = self.client.get(
            self.url,
            {"device_id": "ESP32-HIST", "since": since, "max_points": 20, "page_size": 20},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.data["results"]
        self.assertLessEqual(len(results), 20)
        self.assertGreaterEqual(len(results), 15)
        newest = SensorReading.objects.filter(device_id="ESP32-HIST").first()
        self.assertEqual(results[0]["id"], newest.id)
        oldest_returned = parse_datetime(results[-1]["recorded_at"])
        self.assertLess(oldest_returned, timezone.now() - timedelta(days=3))

    def test_invalid_max_points_is_rejected(self):
        response = self.client.get(self.url, {"device_id": "ESP32-HIST", "max_points": "lots"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
