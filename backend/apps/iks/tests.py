import json
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Profile

from .models import IksReport
from .phones import hash_phone
from .services import corroboration, seed_indicators, sign_whatsapp_body

WHATSAPP_TEST_SECRET = "test-whatsapp-app-secret"


@override_settings(
    WHATSAPP_APP_SECRET=WHATSAPP_TEST_SECRET,
    WHATSAPP_VERIFY_TOKEN="muzaguard-dev",
)
class IksReportingTests(APITestCase):
    def test_ussd_language_screen_uses_the_product_name(self):
        from apps.iks.services import handle_ussd

        screen = handle_ussd("", "0771234567")
        self.assertIn("MuzaGuard", screen)
        self.assertNotIn("Muzaguard", screen)

    def setUp(self):
        seed_indicators()
        self.coordinator = self._user("focal", Profile.ROLE_RESCUE_COORDINATOR)
        self.viewer = self._user("reader", Profile.ROLE_VIEWER)

    def _post_whatsapp(self, payload, *, secret=WHATSAPP_TEST_SECRET, signature="auto"):
        raw = json.dumps(payload).encode("utf-8")
        extra = {}
        if signature == "auto":
            extra["HTTP_X_HUB_SIGNATURE_256"] = sign_whatsapp_body(raw, secret)
        elif signature:
            extra["HTTP_X_HUB_SIGNATURE_256"] = signature
        return self.client.post(
            "/api/iks/whatsapp/",
            data=raw,
            content_type="application/json",
            **extra,
        )

    def _meta(self, messages):
        return {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messaging_product": "whatsapp",
                                "messages": messages,
                            }
                        }
                    ]
                }
            ],
        }

    def _text_message(self, phone, body, message_id):
        return {
            "from": phone,
            "id": message_id,
            "timestamp": "1710000000",
            "type": "text",
            "text": {"body": body},
        }

    def _user(self, username, role):
        user = get_user_model().objects.create_user(username=username, password="Pass12345!")
        Profile.objects.update_or_create(user=user, defaults={"role": role})
        return user

    def _auth(self, user):
        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_ussd_session_saves_a_hashed_report(self):
        phone = "+263771112233"
        welcome = self.client.post("/api/iks/ussd/", {"text": "", "phoneNumber": phone})
        self.assertEqual(welcome.status_code, status.HTTP_200_OK)
        self.assertTrue(welcome.content.startswith(b"CON"))
        self.assertIn(b"yambiro", welcome.content.lower())

        shona_menu = self.client.post("/api/iks/ussd/", {"text": "2", "phoneNumber": phone})
        self.assertIn(b"Chirevo", shona_menu.content)

        indicators_screen = self.client.post("/api/iks/ussd/", {"text": "2*2", "phoneNumber": phone})
        self.assertIn(b"rwizi", indicators_screen.content.lower())

        # Codes are ordered by code. river_muddy is the sixth indicator.
        confidence = self.client.post("/api/iks/ussd/", {"text": "2*2*6", "phoneNumber": phone})
        self.assertIn(b"1-5", confidence.content)

        done = self.client.post("/api/iks/ussd/", {"text": "2*2*6*4", "phoneNumber": phone})
        self.assertTrue(done.content.startswith(b"END"))
        report = IksReport.objects.select_related("indicator").get()
        self.assertEqual(report.indicator.code, "river_muddy")
        self.assertEqual(report.source, IksReport.SOURCE_USSD)
        self.assertEqual(report.confidence, 4)
        self.assertEqual(report.reporter_phone_hash, hash_phone(phone))
        self.assertNotIn(phone, report.reporter_phone_hash)
        self.assertEqual(report.location, Point(31.05, -16.40, srid=4326))

    def test_ussd_registration_and_status_check(self):
        from apps.alerts.models import AlertRecipient

        phone = "+263773445566"
        reg_menu = self.client.post("/api/iks/ussd/", {"text": "2", "phoneNumber": phone})
        self.assertTrue(reg_menu.content.startswith(b"CON"))
        self.assertIn(b"Nyoresa", reg_menu.content)

        name_prompt = self.client.post("/api/iks/ussd/", {"text": "2*1", "phoneNumber": phone})
        self.assertTrue(name_prompt.content.startswith(b"CON"))
        self.assertIn(b"zita", name_prompt.content.lower())
        self.assertLessEqual(len(name_prompt.content), 182)
        self.assertFalse(AlertRecipient.objects.filter(phone_number=phone).exists())

        invalid = self.client.post("/api/iks/ussd/", {"text": "2*1*A", "phoneNumber": phone})
        self.assertTrue(invalid.content.startswith(b"CON"))
        self.assertLessEqual(len(invalid.content), 182)
        self.assertFalse(AlertRecipient.objects.filter(phone_number=phone).exists())

        registered = self.client.post(
            "/api/iks/ussd/",
            {"text": "2*1*A*Tendai Moyo*1*Mapurazi*1*1", "phoneNumber": phone},
        )
        self.assertTrue(registered.content.startswith(b"END"))
        self.assertIn(b"Tendai Moyo", registered.content)
        self.assertIn(b"Mapurazi", registered.content)
        self.assertIn(b"Chadereka Ward 1", registered.content)
        self.assertIn(b"STOP", registered.content)
        self.assertIn(b"KANZURA", registered.content)
        self.assertLessEqual(len(registered.content), 182)
        self.assertNotIn(phone.encode(), registered.content)

        recipient = AlertRecipient.objects.get(phone_number=phone)
        self.assertTrue(recipient.is_active)
        self.assertEqual(recipient.role, AlertRecipient.ROLE_COMMUNITY)
        self.assertEqual(recipient.preferred_language, AlertRecipient.LANG_SHONA)
        self.assertEqual(recipient.registered_via, AlertRecipient.REG_USSD)
        self.assertEqual(recipient.registration_status, AlertRecipient.STATUS_COMPLETE)
        self.assertEqual(recipient.ward, "ward_1")
        self.assertEqual(recipient.village, "Mapurazi")
        self.assertEqual(recipient.community_role, "community_member")
        self.assertEqual(recipient.name, "Tendai Moyo")
        self.assertIsNotNone(recipient.consent_at)

        status_check = self.client.post("/api/iks/ussd/", {"text": "2*3", "phoneNumber": phone})
        self.assertTrue(status_check.content.startswith(b"CON"))
        self.assertIn(b"Makanyoreswa", status_check.content)
        self.assertIn(b"Dzima kunyoresa", status_check.content)

        unsub = self.client.post("/api/iks/ussd/", {"text": "2*3*1", "phoneNumber": phone})
        self.assertTrue(unsub.content.startswith(b"END"))
        recipient.refresh_from_db()
        self.assertFalse(recipient.is_active)

    def test_whatsapp_hi_replies_to_the_stored_number(self):
        from apps.alerts.models import AlertRecipient

        # Web registration stores E.164. Meta's test allow-list matches that
        # value. The webhook ``from`` keeps a trunk 0 after 263.
        raw_from = "2630771234589"
        stored = "+263771234589"
        recipient = AlertRecipient.objects.create(
            name="Ward resident",
            phone_number="0771234589",
            role=AlertRecipient.ROLE_COMMUNITY,
            preferred_channel=AlertRecipient.CHANNEL_WHATSAPP,
        )
        self.assertEqual(recipient.phone_number, stored)

        client = MagicMock()
        client.send_message.return_value = {"messages": [{"id": "wamid.OUT"}]}
        with patch("apps.iks.views.get_whatsapp_client", return_value=client):
            response = self._post_whatsapp(
                self._meta([self._text_message(raw_from, "hi", "wamid.HI1")])
            )
            follow_up = self._post_whatsapp(
                self._meta([self._text_message(raw_from, "not a report", "wamid.HIERR")])
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["replies"][0]["action"], "already_registered")
        self.assertEqual(AlertRecipient.objects.count(), 1)
        recipient.refresh_from_db()
        self.assertEqual(recipient.phone_number, stored)
        self.assertEqual(client.send_message.call_args_list[0].args[0], stored)
        self.assertNotEqual(client.send_message.call_args_list[0].args[0], raw_from)
        self.assertIn("registered", client.send_message.call_args_list[0].args[1].lower())

        self.assertEqual(follow_up.status_code, status.HTTP_200_OK)
        self.assertEqual(follow_up.data["replies"][0]["action"], "report")
        self.assertTrue(follow_up.data["replies"][0]["saved"])
        self.assertIsNone(IksReport.objects.get().indicator_id)
        self.assertEqual(client.send_message.call_args_list[1].args[0], stored)
        self.assertNotIn(raw_from, str(response.data))
        self.assertNotIn(stored, str(response.data))

    def test_whatsapp_reply_send_failure_is_logged_and_returns_200(self):
        raw_from = "2630771112233"
        stored = "+263771112233"

        class FailingClient:
            def send_message(self, phone_number, message):
                raise RuntimeError(
                    "Meta WhatsApp API returned HTTP 400 to 2630771112233: "
                    "(#131030) Recipient phone number not in allowed list"
                )

        with patch("apps.iks.views.get_whatsapp_client", return_value=FailingClient()):
            with self.assertLogs("apps.iks.views", level="WARNING") as captured:
                response = self._post_whatsapp(
                    self._meta([self._text_message(raw_from, "hi", "wamid.FAILHI")])
                )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["replies"][0]["action"], "register")
        self.assertIn("english", response.data["replies"][0]["reply"].lower())
        rendered = "\n".join(captured.output)
        self.assertIn("131030", rendered)
        self.assertIn("+263 77 *** **33", rendered)
        self.assertNotIn(raw_from, rendered)
        self.assertNotIn(stored, rendered)
        self.assertNotIn("771112233", rendered)
        self.assertNotIn(raw_from, str(response.data))

    def test_whatsapp_registration_and_unsubscription(self):
        from apps.alerts.models import AlertRecipient

        wa_phone = "263778889900"
        response = self._post_whatsapp(
            self._meta([self._text_message(wa_phone, "register", "wamid.REG1")])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["replies"][0]["saved"])
        self.assertIn("english", response.data["replies"][0]["reply"].lower())

        recipient = AlertRecipient.objects.get(phone_number="+263778889900")
        self.assertTrue(recipient.is_active)
        self.assertEqual(recipient.registration_status, AlertRecipient.STATUS_IN_PROGRESS)
        self.assertEqual(recipient.role, AlertRecipient.ROLE_COMMUNITY)
        self.assertEqual(recipient.preferred_channel, AlertRecipient.CHANNEL_WHATSAPP)
        self.assertEqual(recipient.registered_via, AlertRecipient.REG_WHATSAPP)

        stop_response = self._post_whatsapp(
            self._meta([self._text_message(wa_phone, "stop", "wamid.STOP1")])
        )
        self.assertEqual(stop_response.status_code, status.HTTP_200_OK)
        recipient.refresh_from_db()
        self.assertFalse(recipient.is_active)

    def test_whatsapp_webhook_saves_a_report_and_replies_in_both_languages(self):
        response = self._post_whatsapp(
            self._meta(
                [
                    self._text_message(
                        "263770009999",
                        "ants_moving 5 -16.41 31.02",
                        "wamid.ANTS1",
                    )
                ]
            )
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        reply = response.data["replies"][0]["reply"]
        self.assertIn("Masvosve", reply)
        self.assertIn("Ants moving", reply)
        report = IksReport.objects.get()
        self.assertEqual(report.source, IksReport.SOURCE_WHATSAPP)
        self.assertEqual(report.confidence, 5)
        self.assertEqual(report.location, Point(31.02, -16.41, srid=4326))
        self.assertEqual(report.reporter_phone_hash, hash_phone("263770009999"))
        self.assertEqual(report.whatsapp_message_id, "wamid.ANTS1")
        self.assertNotIn("263770009999", str(response.data))

    def test_whatsapp_cloud_api_payload_is_accepted(self):
        payload = self._meta(
            [self._text_message("263771000000", "frogs_calling 3", "wamid.FROGS1")]
        )
        response = self._post_whatsapp(payload)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(IksReport.objects.get().source, IksReport.SOURCE_WHATSAPP)

    def test_focal_person_page_requires_a_coordinator(self):
        payload = {
            "indicator_code": "river_muddy",
            "confidence": 4,
            "location": {"lat": -16.4, "lng": 31.05},
            "notes": "Seen at the confluence.",
        }
        self._auth(self.viewer)
        self.assertEqual(
            self.client.post("/api/iks/reports/", payload, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self._auth(self.coordinator)
        created = self.client.post("/api/iks/reports/", payload, format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data["source"], IksReport.SOURCE_FOCAL_PERSON)
        self.assertEqual(created.data["indicator"]["code"], "river_muddy")

    def test_two_reports_raise_review_priority_without_becoming_an_alert(self):
        from apps.alerts.models import Alert

        from .models import Indicator

        indicator = Indicator.objects.get(code="river_muddy")
        now = timezone.now()
        for index, confidence in enumerate((3, 4)):
            report = IksReport(
                indicator=indicator,
                source=IksReport.SOURCE_WHATSAPP,
                location=Point(31.05, -16.40, srid=4326),
                reported_at=now - timedelta(minutes=10),
                confidence=confidence,
                ward="ward_1",
            )
            report.set_reporter_phone(f"+26377005000{index}")
            report.save()
        summary = corroboration(now)
        self.assertEqual(summary["priority"], "noted")
        self.assertFalse(summary["risk_adjusted"])
        self.assertEqual(Alert.objects.count(), 0)

    def test_verify_token_challenge(self):
        response = self.client.get(
            "/api/iks/whatsapp/",
            {"hub.mode": "subscribe", "hub.verify_token": "muzaguard-dev", "hub.challenge": "abc123"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.content, b"abc123")

    def test_whatsapp_status_callback_updates_delivery_on_failure(self):
        from apps.alerts.models import Alert, AlertDelivery

        alert = Alert.objects.create(
            device_id="ESP32-SIM-001",
            risk_level=Alert.RISK_HIGH,
            status=Alert.STATUS_SENT,
            succeeded_count=1,
            failed_count=0,
            total_recipients=1,
        )
        delivery = AlertDelivery.objects.create(
            alert=alert,
            recipient_phone="+263770000002",
            recipient_name="Test Secondary",
            channel="whatsapp",
            status=AlertDelivery.STATUS_SENT,
            sandbox_message_id="wamid.HBgLTEST12345",
        )

        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "statuses": [
                                    {
                                        "id": "wamid.HBgLTEST12345",
                                        "status": "failed",
                                        "recipient_id": "263770000002",
                                        "errors": [
                                            {
                                                "code": 131047,
                                                "title": "Re-engagement message",
                                                "message": "Message failed to send because more than 24 hours have passed.",
                                            }
                                        ],
                                    }
                                ]
                            }
                        }
                    ]
                }
            ]
        }
        res = self._post_whatsapp(payload)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        delivery.refresh_from_db()
        alert.refresh_from_db()
        self.assertEqual(delivery.status, AlertDelivery.STATUS_FAILED)
        self.assertIn("24 hours have passed", delivery.error_message)
        self.assertEqual(alert.failed_count, 1)
        self.assertEqual(alert.succeeded_count, 0)

    def test_ussd_custom_dynamic_service_code(self):
        phone = "+263779998877"
        # Test dialing with arbitrary custom service code assigned by Africa's Talking
        res = self.client.post(
            "/api/iks/ussd/",
            {"text": "*384*88991*1#", "phoneNumber": phone, "serviceCode": "*384*88991#"},
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.content.startswith(b"CON"))
        self.assertIn(b"english", res.content.lower())

    def test_ussd_events_notification(self):
        # Test Africa's Talking session event notification (Events URL)
        res = self.client.post(
            "/api/iks/ussd/events/",
            {
                "sessionId": "ATUid_test123",
                "serviceCode": "*384*10713#",
                "phoneNumber": "+263779998877",
                "status": "Success",
                "durationInSeconds": "14",
                "reason": "Session ended by user",
            },
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.content, b"OK")

    def test_valid_signature_is_accepted(self):
        response = self._post_whatsapp(
            self._meta([self._text_message("263771234567", "river_muddy 4", "wamid.SIGOK")])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["replies"][0]["action"], "report")
        self.assertTrue(response.data["replies"][0]["saved"])

    def test_bad_or_missing_signature_returns_403(self):
        payload = self._meta(
            [self._text_message("263771234567", "river_muddy 4", "wamid.SIGBAD")]
        )
        missing = self._post_whatsapp(payload, signature=None)
        self.assertEqual(missing.status_code, status.HTTP_403_FORBIDDEN)
        bad = self._post_whatsapp(payload, signature="sha256=" + ("ab" * 32))
        self.assertEqual(bad.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(IksReport.objects.count(), 0)

    @override_settings(WHATSAPP_APP_SECRET="", DEBUG=False)
    def test_unset_secret_rejects_posts_when_debug_is_false(self):
        response = self._post_whatsapp(
            self._meta([self._text_message("263771234567", "river_muddy 4", "wamid.NOSECRET")]),
            signature="sha256=" + ("cd" * 32),
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(IksReport.objects.count(), 0)

    @override_settings(WHATSAPP_APP_SECRET="", DEBUG=True)
    def test_unset_secret_allows_posts_when_debug_is_true(self):
        with self.assertLogs("apps.iks.services", level="WARNING") as captured:
            response = self._post_whatsapp(
                self._meta([self._text_message("263771234567", "river_muddy 4", "wamid.DEBUGOK")]),
                signature=None,
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(IksReport.objects.count(), 1)
        self.assertTrue(any("WHATSAPP_APP_SECRET is unset" in line for line in captured.output))

    def test_valid_text_report_is_saved(self):
        response = self._post_whatsapp(
            self._meta([self._text_message("263770001111", "river_muddy 4", "wamid.TEXT1")])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        report = IksReport.objects.select_related("indicator").get()
        self.assertEqual(report.indicator.code, "river_muddy")
        self.assertEqual(report.confidence, 4)
        self.assertEqual(report.whatsapp_message_id, "wamid.TEXT1")
        self.assertEqual(report.reporter_phone_hash, hash_phone("263770001111"))
        self.assertNotIn("263770001111", report.raw_message)
        self.assertNotIn("770001111", str(response.data))

    def test_media_only_without_a_download_is_still_saved_for_review(self):
        """A photo with no caption is an unclassified report, not a help reply.

        Downloading the file needs Meta. This test leaves the token blank so
        the bytes are skipped, and the report is still kept.
        """

        payload = self._meta(
            [
                {
                    "from": "263770002222",
                    "id": "wamid.PHOTO1",
                    "timestamp": "1710000000",
                    "type": "image",
                    "image": {"id": "media-1", "mime_type": "image/jpeg"},
                }
            ]
        )
        response = self._post_whatsapp(payload)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["replies"][0]["saved"])
        report = IksReport.objects.get()
        self.assertIsNone(report.indicator_id)
        self.assertEqual(report.media_type, IksReport.MEDIA_IMAGE)
        self.assertEqual(report.whatsapp_message_id, "wamid.PHOTO1")
        reply = response.data["replies"][0]["reply"]
        self.assertIn("photo", reply.lower())
        self.assertIn("mufananidzo", reply.lower())

    def test_shared_location_without_a_code_returns_help(self):
        payload = self._meta(
            [
                {
                    "from": "263770003333",
                    "id": "wamid.PIN1",
                    "timestamp": "1710000000",
                    "type": "location",
                    "location": {"latitude": -16.41, "longitude": 31.02},
                }
            ]
        )
        response = self._post_whatsapp(payload)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(IksReport.objects.count(), 0)
        reply = response.data["replies"][0]["reply"]
        self.assertIn("river_muddy 4", reply)
        self.assertIn("Tumirai", reply)

    def test_unrecognised_text_is_saved_for_review(self):
        response = self._post_whatsapp(
            self._meta([self._text_message("263770004444", "this is not a report", "wamid.JUNK1")])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["replies"][0]["action"], "report")
        report = IksReport.objects.get()
        self.assertIsNone(report.indicator_id)
        self.assertEqual(report.raw_message, "this is not a report")
        self.assertIn("coordinator", response.data["replies"][0]["reply"].lower())
        self.assertEqual(corroboration()["report_count"], 0)

    def test_sandbox_body_is_ignored_when_debug_is_false(self):
        response = self._post_whatsapp(
            {"from": "263770005555", "text": "river_muddy 4", "phone": "263770005555"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["replies"], [])
        self.assertEqual(IksReport.objects.count(), 0)

    def test_same_wamid_sent_twice_creates_one_report(self):
        payload = self._meta(
            [self._text_message("263770006666", "frogs_calling 5", "wamid.ONCE")]
        )
        first = self._post_whatsapp(payload)
        second = self._post_whatsapp(payload)
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(first.data["replies"][0]["action"], "report")
        self.assertEqual(second.data["replies"][0]["action"], "duplicate")
        self.assertEqual(IksReport.objects.count(), 1)
        self.assertEqual(IksReport.objects.get().whatsapp_message_id, "wamid.ONCE")

    def test_two_confident_reports_within_12_hours_raise_corroboration(self):
        from apps.alerts.models import Alert

        first = self._post_whatsapp(
            self._meta([self._text_message("263770007777", "river_muddy 3", "wamid.CORRO1")])
        )
        second = self._post_whatsapp(
            self._meta([self._text_message("263770008888", "ants_moving 4", "wamid.CORRO2")])
        )
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        IksReport.objects.update(ward="ward_1")
        summary = corroboration()
        self.assertEqual(summary["priority"], "noted")
        self.assertFalse(summary["risk_adjusted"])
        self.assertGreaterEqual(summary["qualifying_report_count"], 2)
        self.assertEqual(summary["min_confidence"], 3)
        self.assertEqual(Alert.objects.count(), 0)

    @override_settings(WHATSAPP_VERIFY_TOKEN="", DEBUG=False)
    def test_verify_token_does_not_fall_back_when_debug_is_false(self):
        response = self.client.get(
            "/api/iks/whatsapp/",
            {"hub.mode": "subscribe", "hub.verify_token": "muzaguard-dev", "hub.challenge": "abc123"},
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    @override_settings(WHATSAPP_VERIFY_TOKEN="", DEBUG=True)
    def test_verify_token_uses_dev_fallback_only_when_debug_is_true(self):
        response = self.client.get(
            "/api/iks/whatsapp/",
            {"hub.mode": "subscribe", "hub.verify_token": "muzaguard-dev", "hub.challenge": "abc123"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.content, b"abc123")



