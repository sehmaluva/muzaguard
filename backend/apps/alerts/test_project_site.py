from django.contrib.gis.geos import Point
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.alerts.models import AlertRecipient
from apps.alerts.registration import match_ward
from apps.alerts.site import apply_project_site_backfill
from apps.iks.models import IksReport, Indicator
from apps.monitoring.identity import bind_node_for_submission
from apps.monitoring.models import MonitoringNode
from apps.sensors.models import SensorReading


class ProjectSiteTests(APITestCase):
    def test_aliases_normalize_and_other_does_not(self):
        for raw in ("ward_1", "Ward 1", "Ward 1 Chadereka", "Chadereka Ward 1", "chadereka", "1"):
            self.assertEqual(match_ward(raw), "ward_1", raw)
        self.assertEqual(match_ward("other"), "other")
        self.assertEqual(match_ward("imwe"), "other")
        self.assertIsNone(match_ward("ward 9"))

    def test_fresh_legacy_ingestion_stores_chadereka_ward_1(self):
        node, error = bind_node_for_submission("ESP32-STATION-01", "")
        self.assertIsNone(error)
        self.assertEqual(node.ward, "ward_1")
        self.assertFalse(node.is_simulated)
        SensorReading.objects.create(
            device_id="ESP32-STATION-01",
            water_level_cm=12,
            recorded_at=timezone.now(),
            gps_status=SensorReading.GPS_NO_FIX,
        )
        again, error = bind_node_for_submission("ESP32-STATION-01", "")
        self.assertIsNone(error)
        self.assertEqual(again.ward, "ward_1")

    def test_backfill_is_conditional_and_idempotent(self):
        MonitoringNode.objects.create(device_id="REAL-BLANK", ward="")
        MonitoringNode.objects.create(device_id="REAL-ALIAS", ward="ward_1")
        MonitoringNode.objects.create(device_id="REAL-OTHER", ward="other")
        MonitoringNode.objects.create(device_id="SIM-BLANK", ward="", is_simulated=True)
        MonitoringNode.objects.create(device_id="REAL-ODD", ward="ward_9")
        blank_person = AlertRecipient(name="Blank", role=AlertRecipient.ROLE_COMMUNITY, ward="")
        blank_person.set_phone("+263771111001")
        blank_person.save()
        other_person = AlertRecipient(name="Other", role=AlertRecipient.ROLE_COMMUNITY, ward="other")
        other_person.set_phone("+263771111002")
        other_person.save()
        indicator = Indicator.objects.get(code="river_muddy")
        blank_report = IksReport.objects.create(
            indicator=indicator,
            source=IksReport.SOURCE_WHATSAPP,
            location=Point(31.05, -16.4, srid=4326),
            reported_at=timezone.now(),
            confidence=4,
            ward="",
        )
        other_report = IksReport.objects.create(
            indicator=indicator,
            source=IksReport.SOURCE_WHATSAPP,
            location=Point(31.05, -16.4, srid=4326),
            reported_at=timezone.now(),
            confidence=4,
            ward="other",
        )

        first = apply_project_site_backfill(MonitoringNode, AlertRecipient, IksReport)
        self.assertIn("REAL-BLANK", first["nodes_assigned"])
        self.assertNotIn("REAL-OTHER", first["nodes_assigned"])
        self.assertNotIn("SIM-BLANK", first["nodes_assigned"])
        self.assertIn("SIM-BLANK", first["simulated_left"])
        self.assertIn("REAL-OTHER", first["other_left"])
        self.assertEqual(first["conflicts"], [{"record": "REAL-ODD", "ward": "ward_9"}])
        self.assertIn(blank_person.pk, first["recipients_assigned"])
        self.assertNotIn(other_person.pk, first["recipients_assigned"])
        self.assertIn(blank_report.pk, first["reports_assigned"])
        self.assertNotIn(other_report.pk, first["reports_assigned"])

        self.assertEqual(MonitoringNode.objects.get(device_id="REAL-BLANK").ward, "ward_1")
        self.assertEqual(MonitoringNode.objects.get(device_id="REAL-OTHER").ward, "other")
        self.assertEqual(MonitoringNode.objects.get(device_id="SIM-BLANK").ward, "")
        self.assertEqual(MonitoringNode.objects.get(device_id="REAL-ODD").ward, "ward_9")
        blank_person.refresh_from_db()
        other_person.refresh_from_db()
        self.assertEqual(blank_person.ward, "ward_1")
        self.assertEqual(other_person.ward, "other")
        blank_report.refresh_from_db()
        other_report.refresh_from_db()
        self.assertEqual(blank_report.ward, "ward_1")
        self.assertEqual(other_report.ward, "other")

        second = apply_project_site_backfill(MonitoringNode, AlertRecipient, IksReport)
        self.assertEqual(second["nodes_assigned"], [])
        self.assertEqual(second["recipients_assigned"], [])
        self.assertEqual(second["reports_assigned"], [])
        self.assertEqual(MonitoringNode.objects.get(device_id="REAL-OTHER").ward, "other")
        self.assertEqual(MonitoringNode.objects.get(device_id="SIM-BLANK").is_simulated, True)
