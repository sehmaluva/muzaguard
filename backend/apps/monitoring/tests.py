from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone
from io import StringIO
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.alerts.models import Alert, AlertDelivery, AlertRecipient
from apps.alerts.services import approve_alert
from apps.core.models import Profile
from apps.iks.models import IksReport, Indicator
from apps.monitoring.models import MonitoringNode
from apps.sensors.models import SensorReading


@override_settings(MUZAGUARD_DEVICE_API_KEY="test-device-key", NODE_READING_STALE_MINUTES=45)
class MonitoringNodeTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="map_viewer", password="ViewerPassword123!")
        Profile.objects.update_or_create(user=self.user, defaults={"role": Profile.ROLE_VIEWER})
        self.coordinator = get_user_model().objects.create_user(
            username="map_coord", password="CoordPassword123!"
        )
        Profile.objects.update_or_create(
            user=self.coordinator, defaults={"role": Profile.ROLE_RESCUE_COORDINATOR}
        )

    def _auth(self, user):
        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _reading(self, device_id, water, minutes_ago, location=None, gps_status="no_fix"):
        return SensorReading.objects.create(
            device_id=device_id,
            location=location,
            water_level_cm=water,
            gps_status=gps_status,
            gps_fix_at=None if location is None else timezone.now() - timedelta(minutes=minutes_ago),
            recorded_at=timezone.now() - timedelta(minutes=minutes_ago),
            is_simulated=False,
        )

    def test_nodes_require_a_dashboard_user(self):
        response = self.client.get("/api/monitoring/nodes/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_summary_has_no_marker_without_a_fix_and_marks_last_known(self):
        MonitoringNode.objects.create(device_id="ESP32-STATION-01", name="River gauge")
        MonitoringNode.objects.create(device_id="NODE-OLD", name="Old gauge", ward="ward_1")
        self._reading("ESP32-STATION-01", 33.0, 6)
        self._reading("ESP32-STATION-01", 34.0, 5)
        self._reading(
            "NODE-OLD",
            20.0,
            80,
            location=Point(31.15, -16.35, srid=4326),
            gps_status=SensorReading.GPS_FIX,
        )
        self._reading("NODE-OLD", 21.0, 70)
        self._auth(self.user)
        response = self.client.get("/api/monitoring/nodes/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        by_id = {item["device_id"]: item for item in response.data["nodes"]}
        self.assertIsNone(by_id["ESP32-STATION-01"]["map_point"])
        self.assertEqual(by_id["ESP32-STATION-01"]["gps"]["status"], "no_fix")
        self.assertEqual(by_id["ESP32-STATION-01"]["contact"], "reporting")
        self.assertNotEqual(by_id["ESP32-STATION-01"]["alert_level"], "normal")
        last = by_id["NODE-OLD"]
        self.assertEqual(last["contact"], "stale")
        self.assertTrue(last["gps"]["is_last_known"])
        self.assertEqual(last["map_point"]["lat"], -16.35)
        self.assertNotEqual(last["map_point"]["lat"], 0)
        self.assertIn("stale", response.data["counts"])
        self.assertIn("reporting", response.data["counts"])
        self.assertIn("alert", response.data["counts"])

    def test_viewer_cannot_assign_a_ward(self):
        MonitoringNode.objects.create(device_id="ESP32-STATION-01", name="River gauge")
        self._auth(self.user)
        response = self.client.patch(
            "/api/monitoring/nodes/ESP32-STATION-01/",
            {"ward": "ward_1"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(MonitoringNode.objects.get(device_id="ESP32-STATION-01").ward, "")

    def test_coordinator_can_set_a_known_ward_and_cannot_invent_one(self):
        MonitoringNode.objects.create(device_id="ESP32-STATION-01", name="River gauge")
        self._auth(self.coordinator)
        bad = self.client.patch(
            "/api/monitoring/nodes/ESP32-STATION-01/",
            {"ward": "ward_9"},
            format="json",
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        denied = self.client.patch(
            "/api/monitoring/nodes/ESP32-STATION-01/",
            {"is_simulated": True},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        good = self.client.patch(
            "/api/monitoring/nodes/ESP32-STATION-01/",
            {"ward": "Chadereka Ward 1", "village": "Chadereka"},
            format="json",
        )
        self.assertEqual(good.status_code, status.HTTP_200_OK, good.data)
        node = MonitoringNode.objects.get(device_id="ESP32-STATION-01")
        self.assertEqual(node.ward, "ward_1")
        self.assertFalse(node.is_simulated)
        self.assertEqual(good.data["association"], "ward")

    def test_only_an_admin_can_create_a_station(self):
        self._auth(self.user)
        denied = self.client.post("/api/monitoring/nodes/", {"device_id": "GAUGE-NEW"}, format="json")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        self._auth(self.coordinator)
        also = self.client.post("/api/monitoring/nodes/", {"device_id": "GAUGE-NEW"}, format="json")
        self.assertEqual(also.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(MonitoringNode.objects.filter(device_id="GAUGE-NEW").exists())

        admin = get_user_model().objects.create_user(username="map_admin", password="AdminPassword123!")
        Profile.objects.update_or_create(user=admin, defaults={"role": Profile.ROLE_ADMIN})
        self._auth(admin)
        created = self.client.post(
            "/api/monitoring/nodes/",
            {"device_id": "GAUGE-NEW", "name": "River gauge", "village": "Mapurazi"},
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        self.assertEqual(created.data["node"]["device_id"], "GAUGE-NEW")
        self.assertEqual(created.data["node"]["ward"], "ward_1")
        self.assertNotIn("node_key", created.data)
        self.assertIn("not verified", created.data["node"]["hardware_note"].lower())
        self.assertIsNone(created.data["node"]["map_point"])
        node = MonitoringNode.objects.get(device_id="GAUGE-NEW")
        self.assertEqual(node.ward, "ward_1")
        self.assertFalse(node.is_simulated)
        self.assertFalse(node.node_key_hash)

        again = self.client.post("/api/monitoring/nodes/", {"device_id": "GAUGE-NEW"}, format="json")
        self.assertEqual(again.status_code, status.HTTP_409_CONFLICT)
        moved = self.client.patch(
            "/api/monitoring/nodes/GAUGE-NEW/",
            {"device_id": "GAUGE-OTHER"},
            format="json",
        )
        self.assertEqual(moved.status_code, status.HTTP_400_BAD_REQUEST)

        outside = self.client.post(
            "/api/monitoring/nodes/",
            {"device_id": "GAUGE-OUT", "ward": "other"},
            format="json",
        )
        self.assertEqual(outside.status_code, status.HTTP_201_CREATED, outside.data)
        self.assertEqual(outside.data["node"]["ward"], "other")
        renamed = self.client.patch(
            "/api/monitoring/nodes/GAUGE-OUT/",
            {"name": "Still outside"},
            format="json",
        )
        self.assertEqual(renamed.status_code, status.HTTP_200_OK)
        self.assertEqual(MonitoringNode.objects.get(device_id="GAUGE-OUT").ward, "other")

        simulated = self.client.post(
            "/api/monitoring/nodes/",
            {"device_id": "GAUGE-SIM", "is_simulated": True, "provision_node_key": True},
            format="json",
        )
        self.assertEqual(simulated.status_code, status.HTTP_201_CREATED, simulated.data)
        self.assertTrue(simulated.data["node"]["is_simulated"])
        self.assertEqual(simulated.data["node"]["ward"], "")
        issued = simulated.data["node_key"]
        self.assertGreaterEqual(len(issued), 8)
        self.assertNotIn(issued, str(simulated.data["node"]))
        listed = self.client.get("/api/monitoring/nodes/")
        blob = str(listed.data)
        self.assertNotIn(issued, blob)
        self.assertTrue(
            next(item["has_node_key"] for item in listed.data["nodes"] if item["device_id"] == "GAUGE-SIM")
        )
        stored = MonitoringNode.objects.get(device_id="GAUGE-SIM").node_key_hash
        self.assertNotEqual(stored, issued)

        placed = self.client.post(
            "/api/monitoring/nodes/",
            {"device_id": "GAUGE-GPS", "lat": -16.4, "lng": 31.05},
            format="json",
        )
        self.assertEqual(placed.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(MonitoringNode.objects.filter(device_id="GAUGE-GPS").exists())

        legacy = self.client.post(
            "/api/sensors/readings/",
            {"device_id": "GAUGE-NEW", "water_level_cm": 12.5, "recorded_at": timezone.now().isoformat()},
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
        )
        self.assertEqual(legacy.status_code, status.HTTP_201_CREATED, legacy.data)
        blocked = self.client.post(
            "/api/sensors/readings/",
            {"device_id": "GAUGE-SIM", "water_level_cm": 12.5, "recorded_at": timezone.now().isoformat()},
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
        )
        self.assertEqual(blocked.status_code, status.HTTP_403_FORBIDDEN)
        accepted = self.client.post(
            "/api/sensors/readings/",
            {"device_id": "GAUGE-SIM", "water_level_cm": 12.5, "recorded_at": timezone.now().isoformat()},
            format="json",
            HTTP_X_DEVICE_API_KEY="test-device-key",
            HTTP_X_NODE_KEY=issued,
        )
        self.assertEqual(accepted.status_code, status.HTTP_201_CREATED, accepted.data)

    def test_approval_messages_only_the_stations_ward(self):
        MonitoringNode.objects.create(device_id="GAUGE", name="Gauge", ward="ward_1")
        here = AlertRecipient.objects.create(
            name="Here",
            phone_number="+263771010101",
            role=AlertRecipient.ROLE_COMMUNITY,
            ward="ward_1",
        )
        elsewhere = AlertRecipient.objects.create(
            name="Elsewhere",
            phone_number="+263771020202",
            role=AlertRecipient.ROLE_COMMUNITY,
            ward="other",
        )
        alert = Alert.objects.create(
            device_id="GAUGE",
            risk_level=Alert.RISK_HIGH,
            forecast_status=Alert.FORECAST_RATE,
            explanation="Rising.",
            message_sent="English.",
            message_english="English.",
            message_shona="Shona.",
            status=Alert.STATUS_PENDING,
        )
        approved = approve_alert(alert.pk, self.coordinator, "Gauge confirmed.")
        phones = {row.recipient_phone for row in AlertDelivery.objects.filter(alert=approved)}
        self.assertIn(here.phone_number, phones)
        self.assertNotIn(elsewhere.phone_number, phones)

    def test_blank_real_station_uses_chadereka_ward_1_and_still_needs_approval(self):
        MonitoringNode.objects.create(device_id="GAUGE", name="Gauge", ward="")
        here = AlertRecipient.objects.create(
            name="Here",
            phone_number="+263771030303",
            role=AlertRecipient.ROLE_COMMUNITY,
            ward="ward_1",
        )
        elsewhere = AlertRecipient.objects.create(
            name="Elsewhere",
            phone_number="+263771030304",
            role=AlertRecipient.ROLE_COMMUNITY,
            ward="other",
        )
        alert = Alert.objects.create(
            device_id="GAUGE",
            risk_level=Alert.RISK_HIGH,
            forecast_status=Alert.FORECAST_RATE,
            explanation="Rising.",
            message_sent="English.",
            message_english="English.",
            message_shona="Shona.",
            status=Alert.STATUS_PENDING,
        )
        self.assertEqual(alert.status, Alert.STATUS_PENDING)
        self.assertEqual(AlertDelivery.objects.count(), 0)
        approved = approve_alert(alert.pk, self.coordinator, "Gauge confirmed.")
        phones = {row.recipient_phone for row in AlertDelivery.objects.filter(alert=approved)}
        self.assertEqual(approved.status, Alert.STATUS_SENT)
        self.assertIn(here.phone_number, phones)
        self.assertNotIn(elsewhere.phone_number, phones)

    def test_other_ward_reports_do_not_raise_this_station(self):
        indicator = Indicator.objects.get(code="R1")
        now = timezone.now()
        MonitoringNode.objects.create(device_id="GAUGE", name="Gauge", ward="ward_1")
        for offset in (20, 0):
            SensorReading.objects.create(
                device_id="GAUGE",
                water_level_cm=10.0 + offset / 20.0,
                recorded_at=now - timedelta(minutes=20 - offset),
                gps_status=SensorReading.GPS_NO_FIX,
            )
        for index in range(2):
            IksReport.objects.create(
                indicator=indicator,
                source=IksReport.SOURCE_USSD,
                location=Point(31.05, -16.40, srid=4326),
                reported_at=now,
                confidence=5,
                ward="other",
            )
        from apps.forecasting.decision import assess_flood_risk

        assessment = assess_flood_risk("GAUGE")
        self.assertFalse(assessment.corroboration_applied)
        self.assertEqual(assessment.risk_level, assessment.sensor_risk_level)

    def test_simulated_seed_is_explicit_and_does_not_queue_sms(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo_nodes", stdout=StringIO())
        call_command("seed_demo_nodes", "--confirm-simulated", stdout=StringIO())
        node = MonitoringNode.objects.get(device_id="SIMULATED-DEMO-01")
        self.assertTrue(node.is_simulated)
        self.assertEqual(node.ward, "")
        end = timezone.now()
        for minutes_ago, water in ((10, 10.0), (0, 40.0)):
            response = self.client.post(
                "/api/sensors/readings/",
                {
                    "device_id": "SIMULATED-DEMO-01",
                    "location": {"lat": -16.35, "lng": 31.15},
                    "water_level_cm": water,
                    "data_quality_flags": {"gps_fix": True, "gps_fix_age_ms": 1000},
                    "recorded_at": (end - timedelta(minutes=minutes_ago)).isoformat(),
                },
                format="json",
                HTTP_X_DEVICE_API_KEY="test-device-key",
                HTTP_X_NODE_KEY="simulated-demo-only",
            )
            self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
            self.assertTrue(response.data["is_simulated"])
        self.assertEqual(Alert.objects.filter(device_id="SIMULATED-DEMO-01").count(), 0)

    def test_one_station_failure_does_not_drop_the_list(self):
        from apps.forecasting.decision import assess_flood_risk

        MonitoringNode.objects.create(device_id="GOOD-GAUGE", name="Good gauge", is_simulated=True)
        MonitoringNode.objects.create(device_id="BAD-GAUGE", name="Bad gauge", is_simulated=False)

        def flaky(device_id, now=None):
            if device_id == "BAD-GAUGE":
                raise RuntimeError("edge-case station summary")
            return assess_flood_risk(device_id, now=now)

        self._auth(self.user)
        with patch("apps.monitoring.services.assess_flood_risk", side_effect=flaky):
            response = self.client.get("/api/monitoring/nodes/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("application/json", response["Content-Type"])
        by_id = {item["device_id"]: item for item in response.data["nodes"]}
        self.assertIn("GOOD-GAUGE", by_id)
        self.assertIn("could not be summarized", by_id["BAD-GAUGE"]["decision_explanation"])
        self.assertIsNone(by_id["BAD-GAUGE"]["map_point"])
