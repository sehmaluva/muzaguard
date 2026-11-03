import hashlib
import json

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.alerts.models import Alert, AlertDelivery, AlertRecipient
from apps.core.models import AuditLog, Profile
from apps.core.phone_crypto import hash_phone
from apps.iks.models import IksReport
from apps.iks.services import sign_whatsapp_body


@override_settings(
    PHONE_ENCRYPTION_KEY="test-encryption-secret",
    PHONE_HASH_KEY="test-hash-secret",
    WHATSAPP_APP_SECRET="test-whatsapp-app-secret",
)
class PhoneProtectionAPITests(APITestCase):
    def setUp(self):
        self.admin = self._user("phone_admin", Profile.ROLE_ADMIN)
        self.coordinator = self._user("phone_coord", Profile.ROLE_RESCUE_COORDINATOR)
        self.viewer = self._user("phone_viewer", Profile.ROLE_VIEWER)
        self.recipient = AlertRecipient.objects.create(
            name="Ward contact",
            phone_number="0772001122",
            role=AlertRecipient.ROLE_COMMUNITY,
        )

    def _user(self, username, role):
        user = get_user_model().objects.create_user(username=username, password="Pass12345!")
        Profile.objects.update_or_create(user=user, defaults={"role": role})
        return get_user_model().objects.get(pk=user.pk)

    def _auth(self, user):
        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _post_signed_whatsapp(self, phone, text, message_id):
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": phone,
                                        "id": message_id,
                                        "type": "text",
                                        "text": {"body": text},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ]
        }
        raw = json.dumps(payload).encode("utf-8")
        signature = sign_whatsapp_body(raw, "test-whatsapp-app-secret")
        return self.client.post(
            "/api/iks/whatsapp/",
            data=raw,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=signature,
        )

    def test_stored_number_is_ciphertext_and_hash_lookup_matches_formats(self):
        self.recipient.refresh_from_db()
        self.assertNotIn("772001122", self.recipient.phone_ciphertext)
        self.assertEqual(self.recipient.phone_number, "+263772001122")
        self.assertEqual(
            AlertRecipient.objects.get(phone_number="263772001122").pk,
            self.recipient.pk,
        )
        self.assertEqual(self.recipient.phone_hash, hash_phone("+263772001122"))

    def test_directory_and_user_list_are_admin_only_and_masked(self):
        for user in (self.viewer, self.coordinator):
            self._auth(user)
            self.assertEqual(self.client.get("/api/alerts/recipients/").status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.get("/api/auth/users/").status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(
                self.client.get(f"/api/alerts/recipients/{self.recipient.pk}/").status_code,
                status.HTTP_403_FORBIDDEN,
            )

        self._auth(self.admin)
        listing = self.client.get("/api/alerts/recipients/")
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        phones = [row["phone_number"] for row in listing.data]
        self.assertIn("+263 77 *** **22", phones)
        self.assertNotIn("+263772001122", str(listing.data))
        self.assertEqual(self.client.get("/api/auth/users/").status_code, status.HTTP_200_OK)

    def test_delivery_phone_is_masked_for_admins_and_hidden_from_other_roles(self):
        alert = Alert.objects.create(
            device_id="SIM-PHONE",
            risk_level=Alert.RISK_HIGH,
            forecast_status=Alert.FORECAST_FALLBACK,
            confidence=0.4,
            explanation="reason",
            message_sent="message",
            status=Alert.STATUS_SENT,
            recipient_phone=self.recipient.phone_number,
        )
        AlertDelivery.objects.create(
            alert=alert,
            recipient_phone="0772001122",
            recipient_name="Ward contact",
            channel="sms",
            status=AlertDelivery.STATUS_SENT,
        )
        self._auth(self.viewer)
        hidden = self.client.get(f"/api/alerts/{alert.pk}/deliveries/")
        self.assertEqual(hidden.status_code, status.HTTP_200_OK)
        self.assertEqual(hidden.data[0]["recipient_phone"], "")
        self.assertNotIn("772001122", str(hidden.data))
        detail = self.client.get(f"/api/alerts/{alert.pk}/")
        self.assertEqual(detail.data["recipient_phone"], "")

        self._auth(self.admin)
        visible = self.client.get(f"/api/alerts/{alert.pk}/deliveries/")
        self.assertEqual(visible.data[0]["recipient_phone"], "+263 77 *** **22")
        self.assertNotIn("+263772001122", str(visible.data))

    def test_admin_phone_update_rehashes_and_writes_an_audit_row_without_the_number(self):
        self._auth(self.coordinator)
        denied = self.client.post(
            f"/api/alerts/recipients/{self.recipient.pk}/phone/",
            {"phone_number": "0773004455"},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self._auth(self.admin)
        blocked = self.client.patch(
            f"/api/alerts/recipients/{self.recipient.pk}/",
            {"phone_number": "0773004455"},
            format="json",
        )
        self.assertEqual(blocked.status_code, status.HTTP_400_BAD_REQUEST)

        updated = self.client.post(
            f"/api/alerts/recipients/{self.recipient.pk}/phone/",
            {"phone_number": "0773004455"},
            format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
        self.assertEqual(updated.data["phone_number"], "+263 77 *** **55")
        self.assertNotIn("773004455", str(updated.data))
        self.recipient.refresh_from_db()
        self.assertEqual(self.recipient.phone_number, "+263773004455")
        self.assertEqual(AlertRecipient.objects.get(phone_number="+263773004455").pk, self.recipient.pk)

        audit = AuditLog.objects.get(action=AuditLog.ACTION_PHONE_UPDATE)
        self.assertEqual(audit.actor, self.admin)
        self.assertEqual(audit.target_id, str(self.recipient.pk))
        self.assertIsNotNone(audit.created_at)
        blob = " ".join(
            [
                audit.action,
                audit.actor_label,
                audit.target_model,
                audit.target_id,
                audit.detail,
                str(audit),
            ]
        )
        self.assertNotIn("773004455", blob)
        self.assertNotIn("+263773004455", blob)

        clash = AlertRecipient.objects.create(name="Other", phone_number="+263774445566")
        conflict = self.client.post(
            f"/api/alerts/recipients/{clash.pk}/phone/",
            {"phone_number": "0773004455"},
            format="json",
        )
        self.assertEqual(conflict.status_code, status.HTTP_400_BAD_REQUEST)

    def test_inbound_ussd_and_whatsapp_match_the_keyed_hash(self):
        ussd_phone = "+263775556677"
        registered = self.client.post(
            "/api/iks/ussd/",
            {"text": "1*1*Tendai Moyo*1*Mapurazi*1*1", "phoneNumber": ussd_phone, "serviceCode": "*384#"},
        )
        self.assertEqual(registered.status_code, status.HTTP_200_OK)
        recipient = AlertRecipient.objects.get(phone_number="0775556677")
        self.assertEqual(recipient.phone_hash, hash_phone(ussd_phone))
        self.assertNotIn("775556677", recipient.phone_ciphertext)
        stopped = self.client.post(
            "/api/iks/ussd/",
            {"text": "1*3*1", "phoneNumber": "0775556677", "serviceCode": "*384#"},
        )
        self.assertEqual(stopped.status_code, status.HTTP_200_OK)
        recipient.refresh_from_db()
        self.assertFalse(recipient.is_active)

        wa_phone = "263776667788"
        created = self._post_signed_whatsapp(wa_phone, "register", "wamid.PHONE.REG")
        self.assertEqual(created.status_code, status.HTTP_200_OK)
        wa_recipient = AlertRecipient.objects.get(phone_number="+263776667788")
        self.assertEqual(wa_recipient.phone_hash, hash_phone(wa_phone))
        self._post_signed_whatsapp("+263776667788", "stop", "wamid.PHONE.STOP")
        wa_recipient.refresh_from_db()
        self.assertFalse(wa_recipient.is_active)

    def test_plaintext_phone_columns_are_gone(self):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT table_name, column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND column_name IN ('phone_number', 'recipient_phone', 'phone_ciphertext', 'phone_hash')
                """
            )
            found = {(table, column) for table, column in cursor.fetchall()}
        self.assertNotIn(("alerts_alertrecipient", "phone_number"), found)
        self.assertNotIn(("alerts_alert", "recipient_phone"), found)
        self.assertNotIn(("alerts_alertdelivery", "recipient_phone"), found)
        self.assertIn(("alerts_alertrecipient", "phone_ciphertext"), found)
        self.assertIn(("alerts_alertrecipient", "phone_hash"), found)


@override_settings(PHONE_ENCRYPTION_KEY="test-encryption-secret", PHONE_HASH_KEY="test-hash-secret")
class PhoneDataMigrationTests(TransactionTestCase):
    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_migration_encrypts_plaintext_and_preserves_unreadable_sha256(self):
        executor = MigrationExecutor(connection)
        executor.migrate(
            [
                ("alerts", "0004_alert_delivery_and_counts"),
                ("iks", "0003_iksreport_media_caption_iksreport_media_mime_type_and_more"),
            ]
        )
        executor = MigrationExecutor(connection)
        state = executor.loader.project_state(
            [
                ("alerts", "0004_alert_delivery_and_counts"),
                ("iks", "0003_iksreport_media_caption_iksreport_media_mime_type_and_more"),
            ]
        )
        Recipient = state.apps.get_model("alerts", "AlertRecipient")
        Recipient.objects.create(name="Legacy", phone_number="0771112233", role="community")
        IndicatorModel = state.apps.get_model("iks", "Indicator")
        Report = state.apps.get_model("iks", "IksReport")
        indicator = IndicatorModel.objects.create(
            code="legacy_sign",
            name_en="Legacy sign",
            name_sn="Chiratidzo",
            category="weather",
            meaning_en="Rain",
            meaning_sn="Mvura",
        )
        plain_digest = hashlib.sha256(b"263770000111").hexdigest()
        Report.objects.create(
            indicator=indicator,
            source="ussd",
            location=Point(31.05, -16.40, srid=4326),
            reported_at=timezone.now(),
            confidence=3,
            reporter_phone_hash=plain_digest,
        )
        Report.objects.create(
            indicator=indicator,
            source="whatsapp",
            location=Point(31.05, -16.40, srid=4326),
            reported_at=timezone.now(),
            confidence=4,
            reporter_phone_hash="+263772223344",
        )
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

        recipient = AlertRecipient.objects.get(phone_number="+263771112233")
        self.assertEqual(recipient.phone_number, "+263771112233")
        self.assertNotIn("771112233", recipient.phone_ciphertext)
        self.assertTrue(recipient.is_active)

        legacy = IksReport.objects.get(reporter_phone_legacy_sha256=plain_digest)
        self.assertEqual(legacy.reporter_phone_hash, "")
        self.assertEqual(legacy.reporter_phone_ciphertext, "")
        migrated = IksReport.objects.exclude(pk=legacy.pk).get()
        self.assertEqual(migrated.reporter_phone_hash, hash_phone("+263772223344"))
        self.assertEqual(migrated.reporter_phone, "+263772223344")
        self.assertEqual(migrated.reporter_phone_legacy_sha256, "")
