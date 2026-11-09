"""Twilio is the primary public SMS path. Africa's Talking can be a second send."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Profile
from apps.monitoring.models import MonitoringNode

from .models import Alert, AlertDelivery, AlertRecipient, SmsChannelSettings
from .services import approve_alert


class FakeSms:
    def __init__(self, message_id):
        self.calls = []
        self.message_id = message_id
        self.fail = False

    def send_sms(self, phone, message):
        self.calls.append(message)
        if self.fail:
            raise RuntimeError("gateway down")
        return {"sandbox_message_id": self.message_id, "sid": self.message_id}


@override_settings(
    TWILIO_ACCOUNT_SID="ACtest",
    TWILIO_AUTH_TOKEN="test-token",
    TWILIO_FROM_NUMBER="+10000000000",
    TWILIO_MESSAGING_SERVICE_SID="",
)
class TwilioChannelTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="sms_coord", password="CoordPassword123!")
        Profile.objects.update_or_create(user=self.user, defaults={"role": Profile.ROLE_RESCUE_COORDINATOR})
        MonitoringNode.objects.create(device_id="GAUGE-SMS", ward="ward_1")
        self.recipient = AlertRecipient.objects.create(
            name="Resident",
            phone_number="+263771234567",
            role=AlertRecipient.ROLE_COMMUNITY,
            ward="ward_1",
            preferred_channel=AlertRecipient.CHANNEL_SMS,
        )
        self.alert = Alert.objects.create(
            device_id="GAUGE-SMS",
            risk_level=Alert.RISK_HIGH,
            forecast_status="rate_of_rise",
            explanation="Rising.",
            message_sent="English warning.",
            message_english="English warning.",
            message_shona="Shona warning.",
            status=Alert.STATUS_PENDING,
        )
        SmsChannelSettings.objects.update_or_create(
            pk=1,
            defaults={"primary_provider": SmsChannelSettings.PRIMARY_TWILIO, "secondary_enabled": True},
        )

    def test_approval_sends_twilio_first_and_africastalking_second_without_blocking(self):
        twilio = FakeSms("SMprimary")
        at = FakeSms("ATsecondary")
        at.fail = True
        with patch("apps.alerts.services.get_twilio_client", return_value=twilio), patch(
            "apps.alerts.services.get_sms_client", return_value=at
        ):
            approved = approve_alert(self.alert.pk, self.user, "Confirmed on the gauge.")
        self.assertEqual(approved.status, Alert.STATUS_SENT)
        self.assertEqual(len(twilio.calls), 1)
        self.assertEqual(len(at.calls), 1)
        self.assertEqual(twilio.calls[0], at.calls[0])
        rows = list(AlertDelivery.objects.filter(alert=approved).order_by("pk"))
        self.assertEqual([row.channel for row in rows], ["twilio", "sms"])
        self.assertEqual(rows[0].status, AlertDelivery.STATUS_SENT)
        self.assertEqual(rows[1].status, AlertDelivery.STATUS_FAILED)

    def test_retry_does_not_send_the_channel_that_already_succeeded(self):
        twilio = FakeSms("SMprimary")
        at = FakeSms("ATsecondary")
        at.fail = True
        with patch("apps.alerts.services.get_twilio_client", return_value=twilio), patch(
            "apps.alerts.services.get_sms_client", return_value=at
        ):
            approve_alert(self.alert.pk, self.user, "Confirmed on the gauge.")
        at.fail = False
        at.message_id = "ATretry"
        with patch("apps.alerts.services.get_twilio_client", return_value=twilio), patch(
            "apps.alerts.services.get_sms_client", return_value=at
        ):
            from .services import retry_failed_deliveries

            ok, failed = retry_failed_deliveries(self.alert.pk, self.user)
        self.assertEqual(ok, 1)
        self.assertEqual(failed, 0)
        self.assertEqual(len(twilio.calls), 1)
        self.assertEqual(AlertDelivery.objects.filter(alert=self.alert, channel="twilio", status="sent").count(), 1)
        self.assertEqual(AlertDelivery.objects.filter(alert=self.alert, channel="sms", status="sent").count(), 1)

    def test_unapproved_warning_is_not_sent(self):
        twilio = FakeSms("SMnone")
        with patch("apps.alerts.services.get_twilio_client", return_value=twilio):
            self.assertEqual(self.alert.status, Alert.STATUS_PENDING)
        self.assertEqual(twilio.calls, [])
        self.assertEqual(AlertDelivery.objects.count(), 0)


class SmsChannelApiTests(APITestCase):
    def setUp(self):
        self.viewer = get_user_model().objects.create_user(username="sms_viewer", password="ViewerPassword123!")
        self.coord = get_user_model().objects.create_user(username="sms_admin", password="CoordPassword123!")
        Profile.objects.update_or_create(user=self.viewer, defaults={"role": Profile.ROLE_VIEWER})
        Profile.objects.update_or_create(user=self.coord, defaults={"role": Profile.ROLE_RESCUE_COORDINATOR})

    def _auth(self, user):
        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_a_viewer_cannot_change_the_provider_and_the_payload_has_no_secret(self):
        self._auth(self.viewer)
        denied = self.client.patch("/api/alerts/sms-channels/", {"primary_provider": "twilio"}, format="json")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        self._auth(self.coord)
        saved = self.client.patch(
            "/api/alerts/sms-channels/",
            {"primary_provider": "twilio", "secondary_enabled": False},
            format="json",
        )
        self.assertEqual(saved.status_code, status.HTTP_200_OK)
        self.assertEqual(saved.data["primary_provider"], "twilio")
        self.assertFalse(saved.data["secondary_enabled"])
        self.assertNotIn("AUTH_TOKEN", str(saved.data))
        self.assertIn("verified", saved.data["trial_note"])
