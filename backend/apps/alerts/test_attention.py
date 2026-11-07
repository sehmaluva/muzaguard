"""Staff notices are not public warnings. These tests use a fake SMS client."""

import threading
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Profile
from apps.iks.models import IksReport, Indicator
from apps.iks.services import corroboration
from apps.monitoring.models import MonitoringNode

from .attention import rearm_due_attention, send_staff_notice
from .models import Alert, AlertDelivery, DutyContact, StaffNotice
from .services import approve_alert, reject_alert


class FakeSms:
    def __init__(self):
        self.calls = []
        self.fail = False
        self.message_id = "ATXid_staff_1"

    def send_sms(self, phone, message):
        self.calls.append((phone, message))
        if self.fail:
            raise RuntimeError("gateway down")
        if not self.message_id:
            return {"SMSMessageData": {"Recipients": [{"status": "Success"}]}}
        return {"SMSMessageData": {"Recipients": [{"status": "Success", "messageId": self.message_id}]}}


class AttentionTests(APITestCase):
    def setUp(self):
        self.sms = FakeSms()
        from .models import AlertRecipient as Recipient

        self.public = Recipient.objects.create(
            name="Resident",
            phone_number="+263773333333",
            role=Recipient.ROLE_PRIMARY,
            ward="ward_1",
        )
        self.rescue = self._user("attn_rescue", Profile.ROLE_RESCUE_COORDINATOR)
        self.viewer = self._user("attn_viewer", Profile.ROLE_VIEWER)
        self.admin = self._user("attn_admin", Profile.ROLE_ADMIN)
        MonitoringNode.objects.create(device_id="GAUGE-1", name="Gauge", ward="ward_1")
        MonitoringNode.objects.create(device_id="GAUGE-2", name="Other", ward="other")
        MonitoringNode.objects.create(device_id="SIM-NODE", name="Sim", ward="ward_1", is_simulated=True)
        self.duty = self._contact("ward_1", DutyContact.SLOT_DUTY, "+263771000001", "Duty")
        self.backup = self._contact("ward_1", DutyContact.SLOT_BACKUP, "+263771000002", "Backup")
        self.other_duty = self._contact("other", DutyContact.SLOT_DUTY, "+263771000003", "Other duty")

    def _user(self, username, role):
        user = get_user_model().objects.create_user(username=username, password="Pass12345!")
        Profile.objects.update_or_create(user=user, defaults={"role": role})
        return user

    def _auth(self, user):
        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _contact(self, ward, slot, phone, name):
        contact = DutyContact(ward=ward, slot=slot, name=name, is_active=True)
        contact.set_phone(phone)
        contact.save()
        return contact

    def _pending(self, device_id="GAUGE-1", **extra):
        return Alert.objects.create(
            device_id=device_id,
            risk_level="high",
            forecast_status="rate_of_rise",
            confidence=0.9,
            explanation="Rising on one station.",
            message_sent="Public warning text that this job must not send.",
            status=Alert.STATUS_PENDING,
            attention_status=Alert.ATTENTION_UNACKNOWLEDGED,
            queued_at=timezone.now(),
            **extra,
        )

    def _send(self, alert, kind="duty", version=None):
        with patch("apps.alerts.services.get_sms_client", return_value=self.sms):
            return send_staff_notice(alert.pk, version or alert.attention_version, kind)

    def test_no_duty_contact_records_a_skip_and_messages_nobody(self):
        self.duty.is_active = False
        self.duty.save(update_fields=["is_active"])
        alert = self._pending()
        self.assertEqual(self._send(alert), "skipped")
        alert.refresh_from_db()
        self.assertEqual(alert.attention_status, Alert.ATTENTION_UNROUTED)
        self.assertIn("No duty coordinator", alert.routing_note)
        notice = StaffNotice.objects.get(alert=alert, kind="duty")
        self.assertEqual(notice.status, StaffNotice.STATUS_SKIPPED)
        self.assertEqual(self.sms.calls, [])
        self.assertEqual(AlertDelivery.objects.filter(alert=alert).count(), 0)

    def test_duty_notice_uses_the_mocked_gateway_and_not_the_public_number(self):
        alert = self._pending()
        self.assertEqual(self._send(alert), "accepted")
        self.assertEqual(len(self.sms.calls), 1)
        phone, body = self.sms.calls[0]
        self.assertEqual(phone, "+263771000001")
        self.assertNotIn("+263773333333", phone)
        self.assertIn("not a public warning", body)
        self.assertNotIn("Public warning text", body)
        notice = StaffNotice.objects.get(alert=alert, kind="duty")
        self.assertEqual(notice.status, StaffNotice.STATUS_ACCEPTED)
        self.assertEqual(notice.provider_message_id, "ATXid_staff_1")
        self.assertIsNotNone(notice.accepted_at)
        self.assertEqual(AlertDelivery.objects.count(), 0)

    def test_other_ward_and_simulated_station_do_not_use_this_duty_contact(self):
        other = self._pending("GAUGE-2")
        simulated = self._pending("SIM-NODE")
        self.assertEqual(self._send(other), "accepted")
        self.assertEqual(self.sms.calls[0][0], "+263771000003")
        self.assertEqual(self._send(simulated), "skipped")
        self.assertEqual(len(self.sms.calls), 1)

    def test_backup_after_the_timeout_and_not_after_acknowledgement(self):
        waiting = self._pending()
        self.assertEqual(self._send(waiting, "backup"), "accepted")
        waiting.refresh_from_db()
        self.assertEqual(waiting.attention_status, Alert.ATTENTION_ESCALATED)
        self.assertEqual(self.sms.calls[0][0], "+263771000002")
        self.assertIn("not a public warning", self.sms.calls[0][1])

        seen = self._pending()
        self._auth(self.rescue)
        marked = self.client.post(f"/api/alerts/{seen.pk}/acknowledge/")
        self.assertEqual(marked.status_code, status.HTTP_200_OK)
        self.assertEqual(marked.data["status"], Alert.STATUS_PENDING)
        self.assertEqual(marked.data["attention_status"], Alert.ATTENTION_ACKNOWLEDGED)
        before = len(self.sms.calls)
        self.assertEqual(self._send(seen, "backup"), "acknowledged")
        self.assertEqual(len(self.sms.calls), before)

    def test_approved_rejected_and_superseded_jobs_do_not_send(self):
        approved = self._pending()
        old_version = approved.attention_version
        with patch("apps.alerts.services.get_sms_client", return_value=self.sms):
            approve_alert(approved.pk, self.rescue, "Send the community warning.")
        approved.refresh_from_db()
        self.assertNotEqual(approved.attention_version, old_version)
        before = len(self.sms.calls)
        self.assertEqual(self._send(approved, version=old_version), "cancelled")
        self.assertEqual(len(self.sms.calls), before)

        rejected = self._pending()
        old_rejected = rejected.attention_version
        with patch("apps.alerts.services.get_sms_client", return_value=self.sms):
            reject_alert(rejected.pk, self.rescue, "Not a flood.")
        before = len(self.sms.calls)
        self.assertEqual(self._send(rejected, version=old_rejected), "cancelled")
        self.assertEqual(len(self.sms.calls), before)

        kept = self._pending()
        companion = self._pending()
        old_companion = companion.attention_version
        with patch("apps.alerts.services.get_sms_client", return_value=self.sms):
            reject_alert(kept.pk, self.rescue, "The whole queue is closed.")
        companion.refresh_from_db()
        self.assertEqual(companion.status, Alert.STATUS_REJECTED)
        self.assertNotEqual(companion.attention_version, old_companion)
        before = len(self.sms.calls)
        self.assertEqual(self._send(companion, version=old_companion), "cancelled")
        self.assertEqual(len(self.sms.calls), before)

    def test_retry_stops_at_three_failures_and_a_success_is_not_repeated(self):
        alert = self._pending()
        self.sms.fail = True
        for _ in range(3):
            self.assertEqual(self._send(alert), "failed")
        self.assertEqual(len(self.sms.calls), 3)
        self.assertEqual(self._send(alert), "failed")
        self.assertEqual(len(self.sms.calls), 3)
        self.sms.fail = False
        self.assertEqual(self._send(alert), "failed")
        self.assertEqual(len(self.sms.calls), 3)

        fresh = self._pending()
        self.sms.fail = True
        self.assertEqual(self._send(fresh), "failed")
        self.sms.fail = False
        self.sms.message_id = "ATXid_staff_2"
        self.assertEqual(self._send(fresh), "accepted")
        calls_after_success = len(self.sms.calls)
        self.assertEqual(self._send(fresh), "duplicate")
        self.assertEqual(len(self.sms.calls), calls_after_success)

    def test_missing_provider_id_is_a_failure_not_delivery(self):
        alert = self._pending()
        self.sms.message_id = ""
        self.assertEqual(self._send(alert), "failed")
        notice = StaffNotice.objects.get(alert=alert)
        self.assertEqual(notice.status, StaffNotice.STATUS_FAILED)
        self.assertIn("Handset delivery was not confirmed", notice.error_message)

    def test_viewer_cannot_acknowledge_or_configure_contacts(self):
        alert = self._pending()
        self._auth(self.viewer)
        denied = self.client.post(f"/api/alerts/{alert.pk}/acknowledge/")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        self._auth(self.rescue)
        also = self.client.post(
            "/api/alerts/duty-contacts/",
            {"ward": "ward_1", "slot": "duty", "name": "New", "phone_number": "+263771000009"},
            format="json",
        )
        self.assertEqual(also.status_code, status.HTTP_403_FORBIDDEN)
        self._auth(self.admin)
        created = self.client.post(
            "/api/alerts/duty-contacts/",
            {"ward": "ward_1", "slot": "duty", "name": "New duty", "phone_number": "+263771000009"},
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("771000009", str(created.data))
        self.assertTrue(created.data["phone_masked"])
        listed = self.client.get("/api/alerts/duty-contacts/")
        self.assertNotIn("+263771000001", str(listed.data))
        self.duty.refresh_from_db()
        self.assertFalse(self.duty.is_active)

    def test_startup_repair_schedules_overdue_work_and_does_not_send(self):
        overdue = self._pending()
        overdue.queued_at = timezone.now() - timedelta(minutes=20)
        overdue.save(update_fields=["queued_at"])
        recent = self._pending()
        recent.queued_at = timezone.now() - timedelta(minutes=1)
        recent.save(update_fields=["queued_at"])
        done = self._pending()
        done.attention_acknowledged_at = timezone.now()
        done.attention_status = Alert.ATTENTION_ACKNOWLEDGED
        done.save(update_fields=["attention_acknowledged_at", "attention_status"])
        already = self._pending()
        StaffNotice.objects.create(
            alert=already,
            kind=StaffNotice.KIND_DUTY,
            version=already.attention_version,
            status=StaffNotice.STATUS_ACCEPTED,
            provider_message_id="already",
        )
        with patch("apps.alerts.tasks.deliver_duty_notice.delay") as delay, patch(
            "apps.alerts.tasks.run_backup_escalation.apply_async"
        ) as later, patch("apps.alerts.services.get_sms_client", return_value=self.sms):
            armed = rearm_due_attention()
        self.assertEqual(armed, 3)
        self.assertEqual(self.sms.calls, [])
        duty_ids = {call.args[0] for call in delay.call_args_list}
        self.assertIn(overdue.pk, duty_ids)
        self.assertIn(recent.pk, duty_ids)
        self.assertNotIn(already.pk, duty_ids)
        self.assertNotIn(done.pk, duty_ids)
        by_alert = {call.kwargs["args"][0]: call.kwargs["countdown"] for call in later.call_args_list}
        self.assertEqual(by_alert[overdue.pk], 0)
        self.assertGreater(by_alert[recent.pk], 60)
        from celery.signals import worker_ready

        self.assertIn("muzaguard-rearm-attention", str(worker_ready.receivers))


class AttentionRaceTests(TransactionTestCase):
    def test_two_callers_produce_one_provider_call(self):
        MonitoringNode.objects.create(device_id="GAUGE-RACE", ward="ward_1")
        contact = DutyContact(ward="ward_1", slot="duty", name="Duty", is_active=True)
        contact.set_phone("+263771000001")
        contact.save()
        alert = Alert.objects.create(
            device_id="GAUGE-RACE",
            risk_level="high",
            forecast_status="rate_of_rise",
            confidence=0.9,
            explanation="Race.",
            message_sent="Do not send this publicly.",
            status=Alert.STATUS_PENDING,
            queued_at=timezone.now(),
        )
        sms = FakeSms()
        barrier = threading.Barrier(2)
        outcomes = []

        def once():
            try:
                barrier.wait(timeout=5)
                with patch("apps.alerts.services.get_sms_client", return_value=sms):
                    outcomes.append(send_staff_notice(alert.pk, alert.attention_version, "duty"))
            finally:
                connection.close()

        threads = [threading.Thread(target=once), threading.Thread(target=once)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(sorted(outcomes), ["accepted", "duplicate"])
        self.assertEqual(len(sms.calls), 1)
        self.assertEqual(StaffNotice.objects.filter(alert=alert, status=StaffNotice.STATUS_ACCEPTED).count(), 1)
