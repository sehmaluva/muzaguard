"""Multi-step alert-recipient registration on USSD, WhatsApp, and SMS."""

import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.alerts.models import Alert, AlertDelivery, AlertRecipient
from apps.alerts.registration import split_sms
from apps.alerts.services import approve_alert
from apps.core.models import Profile
from apps.core.onboarding import SMS_PART_LIMIT, USSD_SCREEN_LIMIT
from apps.core.phone_crypto import encrypt_phone, hash_phone
from apps.iks.models import IksReport
from apps.iks.services import seed_indicators, sign_whatsapp_body

WHATSAPP_TEST_SECRET = "test-whatsapp-app-secret"


@override_settings(
    WHATSAPP_APP_SECRET=WHATSAPP_TEST_SECRET,
    WHATSAPP_VERIFY_TOKEN="muzaguard-dev",
    WHATSAPP_ACCESS_TOKEN="",
    WHATSAPP_PHONE_NUMBER_ID="",
)
class RegistrationFlowTests(APITestCase):
    def setUp(self):
        seed_indicators()
        self.admin = self._user("reg-admin", Profile.ROLE_ADMIN)
        self.rescue = self._user("reg-rescue", Profile.ROLE_RESCUE_COORDINATOR)

    def _user(self, username, role):
        user = get_user_model().objects.create_user(username=username, password="Pass12345!")
        Profile.objects.update_or_create(user=user, defaults={"role": role})
        return user

    def _auth(self, user):
        from rest_framework_simplejwt.tokens import RefreshToken

        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _ussd(self, text, phone="+263771200001"):
        response = self.client.post("/api/iks/ussd/", {"text": text, "phoneNumber": phone})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertLessEqual(len(response.content), USSD_SCREEN_LIMIT)
        return response

    def _meta(self, phone, body, message_id):
        return {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": phone,
                                        "id": message_id,
                                        "timestamp": "1710000000",
                                        "type": "text",
                                        "text": {"body": body},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }

    def _whatsapp(self, phone, body, message_id):
        payload = self._meta(phone, body, message_id)
        raw = json.dumps(payload).encode("utf-8")
        return self.client.post(
            "/api/iks/whatsapp/",
            data=raw,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=sign_whatsapp_body(raw, WHATSAPP_TEST_SECRET),
        )

    def test_ussd_full_flow_reasks_invalid_input_and_confirms(self):
        phone = "+263771200001"
        self.assertTrue(self._ussd("1", phone).content.startswith(b"CON"))
        self.assertIn(b"full name", self._ussd("1*1", phone).content.lower())
        self.assertFalse(AlertRecipient.objects.filter(phone_number=phone).exists())

        invalid_name = self._ussd("1*1*A", phone)
        self.assertIn(b"2-60", invalid_name.content)
        self.assertFalse(AlertRecipient.objects.filter(phone_number=phone).exists())

        self.assertIn(b"ward", self._ussd("1*1*A*Tendai Moyo", phone).content.lower())
        invalid_ward = self._ussd("1*1*A*Tendai Moyo*9", phone)
        self.assertIn(b"1 or 2", invalid_ward.content)
        self.assertFalse(AlertRecipient.objects.filter(phone_number=phone).exists())

        self.assertIn(b"village", self._ussd("1*1*Tendai Moyo*1", phone).content.lower())
        self.assertIn(b"role", self._ussd("1*1*Tendai Moyo*1*Mapurazi", phone).content.lower())
        privacy = self._ussd("1*1*Tendai Moyo*1*Mapurazi*3", phone)
        self.assertTrue(privacy.content.startswith(b"CON"))
        self.assertIn(b"1 Accept", privacy.content)
        self.assertFalse(AlertRecipient.objects.filter(phone_number=phone).exists())

        rejected = self._ussd("1*1*Tendai Moyo*1*Mapurazi*3*0", phone)
        self.assertTrue(rejected.content.startswith(b"CON"))
        self.assertFalse(AlertRecipient.objects.filter(phone_number=phone).exists())

        done = self._ussd("1*1*Tendai Moyo*1*Mapurazi*3*0*1", phone)
        self.assertTrue(done.content.startswith(b"END"))
        self.assertIn(b"Tendai Moyo", done.content)
        self.assertIn(b"Chadereka Ward 1", done.content)
        self.assertIn(b"Mapurazi", done.content)
        self.assertIn(b"+263 77 *** **01", done.content)
        self.assertIn(b"STOP", done.content)
        self.assertIn(b"KANZURA", done.content)
        self.assertNotIn(b"771200001", done.content)

        recipient = AlertRecipient.objects.get(phone_number=phone)
        self.assertEqual(recipient.registration_status, AlertRecipient.STATUS_COMPLETE)
        self.assertEqual(recipient.registration_step, AlertRecipient.STEP_DONE)
        self.assertEqual(recipient.community_role, "ward_coordinator")
        self.assertEqual(recipient.role, AlertRecipient.ROLE_COMMUNITY)
        self.assertEqual(recipient.preferred_language, AlertRecipient.LANG_ENGLISH)
        self.assertIsNotNone(recipient.consent_at)
        self.assertEqual(get_user_model().objects.count(), 2)

        long_name = "N" * 60
        long_village = "V" * 60
        long_done = self._ussd(
            f"2*1*{long_name}*2*{long_village}*2*1",
            "+263771200099",
        )
        self.assertTrue(long_done.content.startswith(b"END"))
        self.assertLessEqual(len(long_done.content), USSD_SCREEN_LIMIT)
        self.assertIn(b"STOP", long_done.content)

    def test_whatsapp_flow_restart_stop_and_iks_gate(self):
        phone = "263771200010"
        stored = "+263771200010"
        before_users = get_user_model().objects.count()

        started = self._whatsapp(phone, "hi", "wamid.REG.1")
        self.assertEqual(started.data["replies"][0]["action"], "register")
        self.assertIn("English", started.data["replies"][0]["reply"])
        recipient = AlertRecipient.objects.get(phone_number=stored)
        self.assertEqual(recipient.registration_status, AlertRecipient.STATUS_IN_PROGRESS)
        self.assertEqual(recipient.registration_step, AlertRecipient.STEP_LANGUAGE)

        not_a_report = self._whatsapp(phone, "river_muddy 4", "wamid.REG.2")
        self.assertEqual(not_a_report.data["replies"][0]["action"], "register")
        self.assertEqual(IksReport.objects.count(), 0)
        recipient.refresh_from_db()
        self.assertEqual(recipient.registration_step, AlertRecipient.STEP_LANGUAGE)

        self._whatsapp(phone, "1", "wamid.REG.3")
        self._whatsapp(phone, "Tendai Moyo", "wamid.REG.4")
        repeated = self._whatsapp(phone, "Tendai Moyo", "wamid.REG.4")
        self.assertIn("ward", repeated.data["replies"][0]["reply"].lower())
        recipient.refresh_from_db()
        self.assertEqual(recipient.registration_step, AlertRecipient.STEP_WARD)
        muddy = self._whatsapp(phone, "the river is muddy and rising", "wamid.REG.5")
        self.assertEqual(muddy.data["replies"][0]["action"], "register")
        self.assertIn("1 or 2", muddy.data["replies"][0]["reply"])
        self.assertEqual(IksReport.objects.count(), 0)
        recipient.refresh_from_db()
        self.assertEqual(recipient.name, "Tendai Moyo")
        self.assertEqual(recipient.registration_step, AlertRecipient.STEP_WARD)

        restarted = self._whatsapp(phone, "restart", "wamid.REG.6")
        self.assertIn("English", restarted.data["replies"][0]["reply"])
        recipient.refresh_from_db()
        self.assertEqual(recipient.registration_step, AlertRecipient.STEP_LANGUAGE)
        self.assertEqual(recipient.name, "")

        self._whatsapp(phone, "2", "wamid.REG.7")
        self._whatsapp(phone, "Rudo Dube", "wamid.REG.8")
        stopped = self._whatsapp(phone, "kanzura", "wamid.REG.9")
        self.assertEqual(stopped.data["replies"][0]["action"], "unregister")
        recipient.refresh_from_db()
        self.assertFalse(recipient.is_active)
        self.assertEqual(IksReport.objects.count(), 0)

        self._whatsapp(phone, "menu", "wamid.REG.10")
        recipient.refresh_from_db()
        self.assertTrue(recipient.is_active)
        self.assertEqual(recipient.registration_step, AlertRecipient.STEP_LANGUAGE)

        answers = ["1", "Tendai Moyo", "1", "Mapurazi", "3", "1"]
        reply = ""
        for index, answer in enumerate(answers, start=11):
            response = self._whatsapp(phone, answer, f"wamid.REG.{index}")
            reply = response.data["replies"][0]["reply"]
        self.assertIn("You are registered", reply)
        self.assertIn("Tendai Moyo", reply)
        self.assertIn("Mapurazi", reply)
        self.assertIn("Ward coordinator", reply)
        self.assertIn("no dashboard access", reply)
        self.assertIn("river_muddy 4", reply)
        self.assertIn("STOP", reply)
        recipient.refresh_from_db()
        self.assertEqual(recipient.registration_status, AlertRecipient.STATUS_COMPLETE)
        self.assertEqual(recipient.community_role, "ward_coordinator")
        self.assertEqual(recipient.role, AlertRecipient.ROLE_COMMUNITY)
        self.assertEqual(recipient.preferred_language, AlertRecipient.LANG_ENGLISH)
        self.assertEqual(get_user_model().objects.count(), before_users)

        again = self._whatsapp(phone, "Hi", "wamid.REG.20")
        self.assertEqual(again.data["replies"][0]["action"], "already_registered")
        self.assertIn("update", again.data["replies"][0]["reply"].lower())

        report = self._whatsapp(phone, "river_muddy 4", "wamid.REG.21")
        self.assertEqual(report.data["replies"][0]["action"], "report")
        self.assertEqual(IksReport.objects.count(), 1)

    def test_sms_reg_accepts_a_full_message_and_rejects_a_partial_one(self):
        bad = self.client.post(
            "/api/alerts/sms/incoming/",
            {"from": "0771200030", "text": "REG Tendai"},
            format="json",
        )
        self.assertEqual(bad.status_code, status.HTTP_200_OK)
        self.assertEqual(bad.data["action"], "register_invalid")
        self.assertIn("REG Tendai Moyo, Ward 1, Mapurazi village", bad.data["reply"])
        self.assertIn("means you accept", bad.data["reply"].lower())
        self.assertFalse(AlertRecipient.objects.filter(phone_number="+263771200030").exists())

        good = self.client.post(
            "/api/alerts/sms/incoming/",
            {
                "from": "0771200030",
                "text": "REG Tendai Moyo, Ward 1, Mapurazi village, village head",
            },
            format="json",
        )
        self.assertEqual(good.data["action"], "register")
        self.assertIn("Tendai Moyo", good.data["reply"])
        self.assertIn("Mapurazi", good.data["reply"])
        self.assertIn("Village head", good.data["reply"])
        self.assertIn("+263 77 *** **30", good.data["reply"])
        self.assertNotIn("771200030", good.data["reply"])
        self.assertIn("means you accept", good.data["reply"].lower())
        for part in split_sms(good.data["reply"]):
            self.assertLessEqual(len(part), SMS_PART_LIMIT)

        recipient = AlertRecipient.objects.get(phone_number="+263771200030")
        self.assertEqual(recipient.registration_status, AlertRecipient.STATUS_COMPLETE)
        self.assertEqual(recipient.ward, "ward_1")
        self.assertEqual(recipient.village, "Mapurazi")
        self.assertEqual(recipient.community_role, "village_head")
        self.assertEqual(recipient.role, AlertRecipient.ROLE_COMMUNITY)
        self.assertEqual(recipient.preferred_language, AlertRecipient.LANG_ENGLISH)
        self.assertIsNotNone(recipient.consent_at)

        shona = self.client.post(
            "/api/alerts/sms/incoming/",
            {"from": "0771200031", "text": "NYORESA Rudo Dube, Other, Kafurambanje"},
            format="json",
        )
        self.assertEqual(shona.data["action"], "register")
        shona_recipient = AlertRecipient.objects.get(phone_number="+263771200031")
        self.assertEqual(shona_recipient.preferred_language, AlertRecipient.LANG_SHONA)
        self.assertEqual(shona_recipient.ward, "other")
        self.assertEqual(shona_recipient.village, "Kafurambanje")
        self.assertEqual(shona_recipient.community_role, "community_member")

    @patch("apps.alerts.services.AfricasTalkingClient")
    def test_broadcast_reaches_only_complete_active_recipients(self, client_class):
        from apps.monitoring.models import MonitoringNode

        MonitoringNode.objects.create(device_id="NODE-REG", name="NODE-REG", ward="ward_1")
        ready = AlertRecipient.objects.create(
            name="Ready Person",
            phone_number="+263771200040",
            preferred_channel=AlertRecipient.CHANNEL_SMS,
            registration_status=AlertRecipient.STATUS_COMPLETE,
            is_active=True,
            ward="ward_1",
        )
        AlertRecipient.objects.create(
            name="Still Typing",
            phone_number="+263771200041",
            preferred_channel=AlertRecipient.CHANNEL_SMS,
            registration_status=AlertRecipient.STATUS_IN_PROGRESS,
            is_active=True,
            ward="ward_1",
        )
        AlertRecipient.objects.create(
            name="Paused Person",
            phone_number="+263771200042",
            preferred_channel=AlertRecipient.CHANNEL_SMS,
            registration_status=AlertRecipient.STATUS_COMPLETE,
            is_active=False,
            ward="ward_1",
        )
        alert = Alert.objects.create(
            device_id="NODE-REG",
            risk_level=Alert.RISK_HIGH,
            forecast_status=Alert.FORECAST_RATE,
            explanation="River rising.",
            message_sent="River flood warning.",
            message_english="River flood warning.",
            message_shona="Yambiro.",
            status=Alert.STATUS_PENDING,
            queued_at=timezone.now(),
        )
        client_class.return_value.send_sms.return_value = {"sandbox_message_id": "AT-REG"}
        approved = approve_alert(alert.pk, self.admin, "The gauge confirms the rise.")
        delivered = {item.recipient_phone for item in AlertDelivery.objects.filter(alert=approved)}
        self.assertEqual(delivered, {ready.phone_number})
        approved.refresh_from_db()
        self.assertEqual(approved.total_recipients, 1)

    def test_admin_edits_profile_fields_and_filters_by_ward_and_status(self):
        self._auth(self.rescue)
        denied = self.client.post(
            "/api/alerts/recipients/",
            {
                "name": "Tendai Moyo",
                "phone_number": "0771200050",
                "ward": "ward_1",
                "village": "Mapurazi",
                "community_role": "community_member",
            },
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self._auth(self.admin)
        created = self.client.post(
            "/api/alerts/recipients/",
            {
                "name": "Tendai Moyo",
                "phone_number": "0771200050",
                "ward": "ward_1",
                "village": "Mapurazi",
                "community_role": "village_head",
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data["registration_status"], "complete")
        self.assertEqual(created.data["phone_number"], "+263 77 *** **50")
        self.assertEqual(created.data["ward"], "ward_1")
        self.assertNotIn("771200050", str(created.data))

        updated = self.client.patch(
            f"/api/alerts/recipients/{created.data['id']}/",
            {
                "ward": "other",
                "village": "Kafurambanje",
                "community_role": "ward_coordinator",
                "registration_status": "complete",
            },
            format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
        self.assertEqual(updated.data["ward"], "other")
        self.assertEqual(updated.data["village"], "Kafurambanje")
        self.assertEqual(updated.data["community_role"], "ward_coordinator")

        AlertRecipient.objects.create(
            name="Half Done",
            phone_number="+263771200051",
            ward="ward_1",
            registration_status=AlertRecipient.STATUS_IN_PROGRESS,
        )
        listing = self.client.get("/api/alerts/recipients/?ward=other&registration_status=complete")
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual([row["name"] for row in listing.data], ["Tendai Moyo"])

        self._auth(self.rescue)
        blocked = self.client.patch(
            f"/api/alerts/recipients/{created.data['id']}/",
            {"village": "Somewhere"},
            format="json",
        )
        self.assertEqual(blocked.status_code, status.HTTP_403_FORBIDDEN)


@override_settings(PHONE_ENCRYPTION_KEY="test-encryption-secret", PHONE_HASH_KEY="test-hash-secret")
class RegistrationMigrationTests(TransactionTestCase):
    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_existing_rows_are_marked_complete(self):
        executor = MigrationExecutor(connection)
        executor.migrate([("alerts", "0008_alter_alertrecipient_preferred_language")])
        executor = MigrationExecutor(connection)
        state = executor.loader.project_state(
            [("alerts", "0008_alter_alertrecipient_preferred_language")]
        )
        Recipient = state.apps.get_model("alerts", "AlertRecipient")
        Recipient.objects.create(
            name="Already There",
            phone_ciphertext=encrypt_phone("+263771234567"),
            phone_hash=hash_phone("+263771234567"),
            role="community",
            is_active=True,
        )

        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

        recipient = AlertRecipient.objects.get(phone_number="+263771234567")
        self.assertEqual(recipient.registration_status, AlertRecipient.STATUS_COMPLETE)
        self.assertEqual(recipient.registration_step, AlertRecipient.STEP_DONE)
        self.assertTrue(recipient.is_active)
