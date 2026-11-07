from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Profile
from apps.forecasting.decision import FloodAssessment
from apps.monitoring.models import MonitoringNode

from .africastalking_client import MockAfricasTalkingClient
from .models import Alert, AlertRecipient
from .services import check_and_escalate_unacknowledged_alerts, trigger_alert_for_device


class AlertsTests(APITestCase):
    def setUp(self):
        self.primary = AlertRecipient.objects.create(name="Primary test", phone_number="+263771111111", role=AlertRecipient.ROLE_PRIMARY)
        self.secondary = AlertRecipient.objects.create(name="Secondary test", phone_number="+263772222222", role=AlertRecipient.ROLE_SECONDARY)
        self.rescue = self._user("rescue", Profile.ROLE_RESCUE_COORDINATOR)
        self.viewer = self._user("viewer", Profile.ROLE_VIEWER)
        self.admin = self._user("admin", Profile.ROLE_ADMIN)

    def _user(self, username, role):
        user = get_user_model().objects.create_user(username=username, password="Pass12345!")
        Profile.objects.update_or_create(user=user, defaults={"role": role})
        return get_user_model().objects.get(pk=user.pk)

    def _auth(self, user):
        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _link(self, device_id, ward="ward_1"):
        MonitoringNode.objects.update_or_create(
            device_id=device_id,
            defaults={"name": device_id, "ward": ward, "is_simulated": False},
        )
        AlertRecipient.objects.filter(ward="").update(ward=ward)

    def _assessment(self, risk="high", assessment_status="ml_prediction"):
        return FloodAssessment(assessment_status, risk, 0.91, "Rapid water-level rise detected.", [1, 2, 3])

    @patch("apps.alerts.services.AfricasTalkingClient")
    @patch("apps.alerts.services.assess_flood_risk")
    def test_high_risk_queues_warning_until_a_person_approves(self, assess, client_class):
        assess.return_value = self._assessment()
        self._link("SIM-001")
        alerts = trigger_alert_for_device("SIM-001")
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].status, Alert.STATUS_PENDING)
        self.assertIn("BVAIPO PA RWIZI", alerts[0].message_shona)
        self.assertIn("higher ground", alerts[0].message_english)
        client_class.assert_not_called()

        from .services import approve_alert

        client_class.return_value = MockAfricasTalkingClient()
        approved = approve_alert(alerts[0].pk, self.rescue, "River gauge and reports agree.")
        self.assertEqual(approved.status, Alert.STATUS_SENT)
        self.assertTrue(
            approved.deliveries.filter(sandbox_message_id__startswith="AT-MOCK-").exists()
        )
        self.assertEqual(approved.approved_by, self.rescue)
        self.assertIn("BVAIPO PA RWIZI", approved.message_shona)
        self.assertIn("higher ground", approved.message_english)

    @patch("apps.alerts.services.assess_flood_risk")
    def test_non_high_and_unknown_create_no_alert(self, assess):
        # Low and unknown do not queue. Moderate does: the rate rule's moderate
        # band is a real warning and waits for a coordinator. The station must
        # be linked to a ward or the queue refuses to pick recipients.
        self._link("SIM-001")
        for risk, assessment_status in (("low", "ml_prediction"), (None, "unknown")):
            assess.return_value = self._assessment(risk, assessment_status)
            self.assertEqual(trigger_alert_for_device("SIM-001"), [])
        assess.return_value = self._assessment("moderate", "rate_of_rise")
        queued = trigger_alert_for_device("SIM-001")
        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0].status, Alert.STATUS_PENDING)
        self.assertEqual(queued[0].risk_level, Alert.RISK_MODERATE)

    @patch("apps.alerts.services.AfricasTalkingClient")
    @patch("apps.alerts.services.assess_flood_risk")
    def test_approval_continues_after_one_recipient_failure(self, assess, client_class):
        from .services import approve_alert

        assess.return_value = self._assessment()
        client = client_class.return_value

        def send_sms(_phone, _message):
            send_sms.calls += 1
            if send_sms.calls == 1:
                raise RuntimeError("network")
            return {"sandbox_message_id": "AT-OK"}

        send_sms.calls = 0
        client.send_sms.side_effect = send_sms
        AlertRecipient.objects.create(
            name="Primary 2",
            phone_number="+263773333333",
            role=AlertRecipient.ROLE_PRIMARY,
            ward="ward_1",
        )
        self._link("SIM-001")
        alerts = trigger_alert_for_device("SIM-001")
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].status, Alert.STATUS_PENDING)
        approved = approve_alert(alerts[0].pk, self.rescue, "Confirmed on the gauge.")
        self.assertEqual(approved.status, Alert.STATUS_SENT)
        self.assertEqual(approved.failed_count, 1)
        self.assertGreaterEqual(approved.succeeded_count, 1)
        from .models import AlertDelivery

        delivery_states = set(
            AlertDelivery.objects.filter(alert=approved).values_list("status", flat=True)
        )
        self.assertEqual(delivery_states, {AlertDelivery.STATUS_FAILED, AlertDelivery.STATUS_SENT})

    def test_trigger_endpoint_authentication_and_roles(self):
        url = "/api/alerts/trigger/SIM-001/"
        self.assertEqual(self.client.post(url, format="json").status_code, status.HTTP_401_UNAUTHORIZED)
        self._auth(self.viewer)
        with patch("apps.alerts.views.trigger_alert_for_device", return_value=[]):
            self.assertEqual(self.client.post(url, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self._auth(self.rescue)
        with patch("apps.alerts.views.trigger_alert_for_device", return_value=[]):
            response = self.client.post(url, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["alerts"], [])

    @patch("apps.alerts.services.assess_flood_risk")
    def test_high_risk_without_primary_recipient_is_reported(self, assess):
        assess.return_value = self._assessment()
        self._link("SIM-001")
        AlertRecipient.objects.all().delete()
        self._auth(self.rescue)
        response = self.client.post("/api/alerts/trigger/SIM-001/", format="json")
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("ward", response.data["detail"].lower())

    def test_list_and_detail_require_viewer_or_above(self):
        alert = Alert.objects.create(device_id="SIM-001", risk_level="high", forecast_status="fallback", confidence=0.4, explanation="reason", message_sent="message", recipient_phone=self.primary.phone_number, status=Alert.STATUS_SENT, sandbox_message_id="AT-1", sent_at=timezone.now())
        self.assertEqual(self.client.get("/api/alerts/").status_code, status.HTTP_401_UNAUTHORIZED)
        self._auth(self.viewer)
        listing = self.client.get("/api/alerts/?device_id=SIM-001&status=sent")
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(listing.data["count"], 1)
        detail = self.client.get(f"/api/alerts/{alert.pk}/")
        self.assertEqual(detail.status_code, status.HTTP_200_OK)

    def test_acknowledgment_updates_alert_and_rejects_repeat(self):
        alert = Alert.objects.create(
            device_id="SIM-001",
            risk_level="high",
            forecast_status="fallback",
            confidence=0.4,
            explanation="reason",
            message_sent="message",
            recipient_phone=self.primary.phone_number,
            status=Alert.STATUS_PENDING,
            attention_status=Alert.ATTENTION_UNACKNOWLEDGED,
        )
        url = f"/api/alerts/{alert.pk}/acknowledge/"
        self._auth(self.viewer)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_403_FORBIDDEN)
        self._auth(self.rescue)
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        alert.refresh_from_db()
        self.assertEqual(alert.status, Alert.STATUS_PENDING)
        self.assertEqual(alert.attention_status, Alert.ATTENTION_ACKNOWLEDGED)
        self.assertIsNotNone(alert.attention_acknowledged_at)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_409_CONFLICT)

    @override_settings(ALERTS_ESCALATION_MINUTES=15)
    @patch("apps.alerts.services.AfricasTalkingClient")
    def test_escalation_only_processes_old_unacknowledged_alerts(self, client_class):
        self._link("OLD")
        self._link("RECENT")
        old = Alert.objects.create(device_id="OLD", risk_level="high", forecast_status="fallback", confidence=0.4, explanation="old reason", message_sent="old message", recipient_phone=self.primary.phone_number, status=Alert.STATUS_SENT, sent_at=timezone.now() - timedelta(minutes=20))
        recent = Alert.objects.create(device_id="RECENT", risk_level="high", forecast_status="fallback", confidence=0.4, explanation="recent reason", message_sent="recent message", recipient_phone=self.primary.phone_number, status=Alert.STATUS_SENT, sent_at=timezone.now() - timedelta(minutes=5))
        client_class.return_value.send_sms.return_value = {"sandbox_message_id": "AT-ESC"}
        escalated = check_and_escalate_unacknowledged_alerts()
        self.assertEqual([a.pk for a in escalated], [old.pk])
        old.refresh_from_db()
        recent.refresh_from_db()
        self.assertEqual(old.status, Alert.STATUS_ESCALATED)
        self.assertIsNotNone(old.escalated_at)
        self.assertEqual(recent.status, Alert.STATUS_SENT)
        secondary_alert = Alert.objects.exclude(pk__in=[old.pk, recent.pk]).get()
        self.assertEqual(secondary_alert.recipient_phone, self.secondary.phone_number)

    @patch("apps.alerts.views.check_and_escalate_unacknowledged_alerts", return_value=[])
    def test_escalation_endpoint_is_admin_only(self, check):
        url = "/api/alerts/escalate-check/"
        self._auth(self.rescue)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_403_FORBIDDEN)
        self._auth(self.admin)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_200_OK)
        check.assert_called_once_with()

    def test_mock_client_is_selected_without_credentials(self):
        with override_settings(AFRICASTALKING_USERNAME="", AFRICASTALKING_API_KEY=""):
            from .africastalking_client import AfricasTalkingClient
            client = AfricasTalkingClient()
            self.assertTrue(client.using_mock)
            self.assertIn("sandbox_message_id", client.send_sms("+263770000000", "test"))

    def test_inbound_sms_africastalking_format(self):
        # 1. Incoming SMS with Africa's Talking payload
        payload = {"from": "0779998888", "text": "REG Tendai Moyo, Ward 1, Mapurazi village"}
        response = self.client.post("/api/alerts/sms/incoming/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["action"], "register")

        recipient = AlertRecipient.objects.get(phone_number="+263779998888")
        self.assertTrue(recipient.is_active)
        self.assertEqual(recipient.role, AlertRecipient.ROLE_COMMUNITY)
        self.assertEqual(recipient.registered_via, AlertRecipient.REG_SMS)
        self.assertEqual(recipient.registration_status, AlertRecipient.STATUS_COMPLETE)
        self.assertEqual(recipient.name, "Tendai Moyo")
        self.assertEqual(recipient.village, "Mapurazi")

        # 2. Incoming STOP SMS opts out
        stop_resp = self.client.post("/api/alerts/sms/incoming/", {"from": "0779998888", "text": "STOP"})
        self.assertEqual(stop_resp.status_code, status.HTTP_200_OK)
        recipient.refresh_from_db()
        self.assertFalse(recipient.is_active)

    def test_inbound_sms_twilio_format(self):
        # Incoming SMS with Twilio payload (From, Body)
        payload = {"From": "+263775554433", "Body": "NYORESA Rudo Dube, Ward 1, Mapurazi village"}
        response = self.client.post("/api/alerts/sms/incoming/", payload)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["action"], "register")

        recipient = AlertRecipient.objects.get(phone_number="+263775554433")
        self.assertEqual(recipient.preferred_language, AlertRecipient.LANG_SHONA)
        self.assertTrue(recipient.is_active)

    def test_recipient_list_create_and_update_api(self):
        self._auth(self.rescue)
        post_data = {
            "name": "Village Head Chadereka",
            "phone_number": "0771239999",
            "role": AlertRecipient.ROLE_COMMUNITY,
            "preferred_language": "sn",
            "village": "Village 4, Ward 1",
        }
        denied = self.client.post("/api/alerts/recipients/", post_data, format="json")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self._auth(self.admin)
        create_resp = self.client.post("/api/alerts/recipients/", post_data, format="json")
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(create_resp.data["phone_number"], "+263 77 *** **99")
        self.assertNotIn("771239999", str(create_resp.data))

        list_resp = self.client.get("/api/alerts/recipients/?role=community")
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(list_resp.data), 1)

    @patch("apps.alerts.services.AfricasTalkingClient")
    def test_approved_alert_broadcasts_to_database_recipients(self, client_class):
        from .services import approve_alert

        # Seed two community recipients in database: one Shona, one WhatsApp
        self._link("NODE-TEST")
        community_sms = AlertRecipient.objects.create(
            name="Shona Resident",
            phone_number="+263771000111",
            role=AlertRecipient.ROLE_COMMUNITY,
            preferred_language=AlertRecipient.LANG_SHONA,
            preferred_channel=AlertRecipient.CHANNEL_SMS,
            is_active=True,
            ward="ward_1",
        )
        community_wa = AlertRecipient.objects.create(
            name="WhatsApp Resident",
            phone_number="+263772000222",
            role=AlertRecipient.ROLE_COMMUNITY,
            preferred_language=AlertRecipient.LANG_ENGLISH,
            preferred_channel=AlertRecipient.CHANNEL_WHATSAPP,
            is_active=True,
            ward="ward_1",
        )

        # Trigger queued alert for primary coordinator
        alert = Alert.objects.create(
            device_id="NODE-TEST",
            risk_level=Alert.RISK_HIGH,
            forecast_status=Alert.FORECAST_ML,
            confidence=0.88,
            explanation="River level high.",
            message_sent="Shona warning.\nEnglish warning.",
            message_shona="Yambiro yeRwizi.",
            message_english="River flood warning.",
            channel=Alert.CHANNEL_SMS,
            recipient_phone=self.primary.phone_number,
            status=Alert.STATUS_PENDING,
        )

        mock_sms = MockAfricasTalkingClient()
        client_class.return_value = mock_sms

        with patch("apps.alerts.services.get_whatsapp_client") as get_wa:
            from .whatsapp_client import MockMetaWhatsAppClient
            get_wa.return_value = MockMetaWhatsAppClient()

            approved = approve_alert(alert.pk, self.rescue, "Corroborated by sensor and reports.")
            self.assertEqual(approved.status, Alert.STATUS_SENT)

            from .models import AlertDelivery

            sms_dispatch = AlertDelivery.objects.get(alert=approved, recipient_phone=community_sms.phone_number)
            self.assertEqual(sms_dispatch.status, AlertDelivery.STATUS_SENT)
            self.assertEqual(sms_dispatch.channel, "sms")
            self.assertEqual(sms_dispatch.message_text, "Yambiro yeRwizi.")

            wa_dispatch = AlertDelivery.objects.get(alert=approved, recipient_phone=community_wa.phone_number)
            self.assertEqual(wa_dispatch.status, AlertDelivery.STATUS_SENT)
            self.assertEqual(wa_dispatch.channel, "whatsapp")
            self.assertEqual(wa_dispatch.message_text, "River flood warning.")

