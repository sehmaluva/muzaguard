"""Who may file a flood sign, and who only receives warnings."""

from django.contrib.gis.geos import Point
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.alerts.models import AlertRecipient
from apps.alerts.registration import (
    ROLE_COORDINATOR,
    ROLE_HEAD,
    ROLE_IKS_PROVIDER,
    ROLE_MEMBER,
    ROLE_NGO,
)
from apps.alerts.services import recipients_for_broadcast
from apps.forecasting.three_check import station_decision
from apps.iks.models import IksReport, Indicator
from apps.iks.services import seed_indicators
from apps.iks.trusted import trusted_recipient
from apps.monitoring.models import MonitoringNode


class ReporterAccessTests(APITestCase):
    def setUp(self):
        seed_indicators()
        MonitoringNode.objects.create(device_id="NODE-ROLE", name="Station", ward="ward_1", is_simulated=False)

    def _person(self, phone, role):
        person = AlertRecipient(
            name="Person",
            community_role=role,
            ward="ward_1",
            is_active=True,
            registration_status=AlertRecipient.STATUS_COMPLETE,
        )
        person.set_phone(phone)
        person.save()
        return person

    def _sms(self, local_phone):
        return self.client.post(
            "/api/alerts/sms/incoming/",
            {"from": local_phone, "text": "river above tree marks"},
            format="json",
        )

    def test_ngo_and_resident_receive_warnings_but_cannot_file_iks(self):
        ngo = self._person("+263771110201", ROLE_NGO)
        resident = self._person("+263771110202", ROLE_MEMBER)
        self.assertIsNone(trusted_recipient(ngo.phone_number))
        self.assertIsNone(trusted_recipient(resident.phone_number))
        self.assertEqual(self._sms("0771110201").data["action"], "rejected")
        self.assertEqual(self._sms("0771110202").data["action"], "rejected")
        self.assertEqual(IksReport.objects.count(), 0)
        phones = set(recipients_for_broadcast(ward="ward_1").values_list("phone_hash", flat=True))
        self.assertIn(ngo.phone_hash, phones)
        self.assertIn(resident.phone_hash, phones)

    def test_self_registered_resident_cannot_file_iks(self):
        joined = self.client.post(
            "/api/alerts/sms/incoming/",
            {"from": "0771110203", "text": "REG Tendai Moyo, Ward 1, Mapurazi village"},
            format="json",
        )
        self.assertEqual(joined.data["action"], "register")
        person = AlertRecipient.objects.get(phone_number="+263771110203")
        self.assertEqual(person.community_role, ROLE_MEMBER)
        report = self._sms("0771110203")
        self.assertEqual(report.data["action"], "rejected")
        self.assertEqual(IksReport.objects.count(), 0)

    def test_village_head_chief_and_iks_provider_can_file(self):
        self._person("+263771110204", ROLE_HEAD)
        self._person("+263771110206", ROLE_COORDINATOR)
        self._person("+263771110205", ROLE_IKS_PROVIDER)
        self.assertIsNotNone(trusted_recipient("+263771110204"))
        self.assertIsNotNone(trusted_recipient("+263771110206"))
        self.assertIsNotNone(trusted_recipient("+263771110205"))
        self.assertEqual(self._sms("0771110204").data["action"], "report")
        self.assertEqual(self._sms("0771110206").data["action"], "report")
        self.assertEqual(self._sms("0771110205").data["action"], "report")
        self.assertEqual(IksReport.objects.count(), 3)
        head = station_decision("NODE-ROLE", timezone.now())
        self.assertTrue(head["iks_check"])
        self.assertGreaterEqual(len(head["contributing_report_ids"]), 1)

    def test_demoted_iks_provider_cannot_file_or_count(self):
        person = self._person("+263771110207", ROLE_IKS_PROVIDER)
        person.community_role = ROLE_MEMBER
        person.save(update_fields=["community_role"])
        self.assertIsNone(trusted_recipient("+263771110207"))
        self.assertEqual(self._sms("0771110207").data["action"], "rejected")
        indicator = Indicator.objects.get(code="R1")
        stored = IksReport(
            indicator=indicator,
            source=IksReport.SOURCE_SMS,
            location=Point(31.05, -16.4, srid=4326),
            reported_at=timezone.now(),
            confidence=4,
            ward="ward_1",
        )
        stored.set_reporter_phone("+263771110207")
        stored.save()
        decision = station_decision("NODE-ROLE", timezone.now())
        self.assertFalse(decision["iks_check"])
        self.assertEqual(decision["contributing_report_ids"], [])
