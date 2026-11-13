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


    def _menu_report(self, phone, code, confidence, message_id, language="en"):
        from .registry import MENU_INDICATORS
        row = next(r for r in MENU_INDICATORS if r["code"] == code)
        from apps.iks.trusted import grant_trusted_reporter
        grant_trusted_reporter(phone if str(phone).startswith("+") else f"+{phone}")
        steps = ["lang:"+language,"main:report","group:"+row["category"],"sign:"+code,"confidence:"+str(confidence),"confirm:send"]
        for index, token in enumerate(steps):
            mid = message_id if index == len(steps)-1 else message_id+".step"+str(index)
            message = {"from":phone,"id":mid,"type":"interactive","interactive":{"list_reply":{"id":token}}}
            response = self._post_whatsapp(self._meta([message]))
            self.assertEqual(response.status_code,200)
        return response

    def _auth(self, user):
        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_ussd_session_saves_a_hashed_report(self):
        phone = "+263771112233"
        welcome = self.client.post("/api/iks/ussd/", {"text":"", "phoneNumber":phone})
        self.assertIn(b"Taura chiratidzo", welcome.content)
        self.assertLessEqual(len(welcome.content),160)
        from apps.iks.trusted import grant_trusted_reporter
        grant_trusted_reporter(phone)
        confirm = self.client.post("/api/iks/ussd/", {"text":"1*5*1*4", "phoneNumber":phone})
        self.assertTrue(confirm.content.startswith(b"CON"))
        self.assertEqual(IksReport.objects.count(),0)
        done = self.client.post("/api/iks/ussd/", {"text":"1*5*1*4*1", "phoneNumber":phone})
        self.assertTrue(done.content.startswith(b"END"))
        report = IksReport.objects.get()
        self.assertEqual(report.indicator.code,"R1")
        self.assertEqual(report.reporter_phone_hash,hash_phone(phone))
        self.assertEqual((report.confidence,report.language,report.group),(4,"sn","river"))

    def test_ussd_language_preference_does_not_imply_registration(self):
        from apps.alerts.models import AlertRecipient
        phone="+263773445566"
        self.client.post("/api/iks/ussd/", {"text":"", "phoneNumber":phone})
        recipient=AlertRecipient.objects.get(phone_number=phone)
        self.assertFalse(recipient.is_active)
        self.assertIsNone(recipient.consent_at)
        self.assertEqual(recipient.preferred_language,"sn")
        reply=self.client.post("/api/iks/ussd/", {"text":"4", "phoneNumber":phone})
        self.assertIn(b"Report a sign",reply.content)
        recipient.refresh_from_db();self.assertEqual(recipient.preferred_language,"en")

    def test_whatsapp_hi_replies_to_the_stored_number(self):
        from apps.alerts.models import AlertRecipient
        raw_from="2630771234589";stored="+263771234589"
        AlertRecipient.objects.create(phone_number=stored,preferred_language="en")
        client=MagicMock()
        with patch("apps.iks.views.get_whatsapp_client",return_value=client):
            response=self._post_whatsapp(self._meta([self._text_message(raw_from,"hi","wamid.HI1")]))
        self.assertEqual(response.data["replies"][0]["action"],"menu")
        self.assertEqual(client.send_interactive.call_args.args[0],stored)
        self.assertNotIn(stored,str(response.data))
        self.assertEqual(IksReport.objects.count(),0)

    def test_whatsapp_reply_send_failure_is_logged_and_returns_200(self):
        class FailingClient:
            def send_interactive(self, phone_number, message):
                raise RuntimeError("Meta HTTP 400: (#131030) Recipient 2630771112233 not allowed")
        with patch("apps.iks.views.get_whatsapp_client",return_value=FailingClient()):
            with self.assertLogs("apps.iks.views",level="WARNING") as captured:
                response=self._post_whatsapp(self._meta([self._text_message("2630771112233","hi","wamid.FAILHI")]))
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.data["replies"][0]["reply"]["type"],"button")
        rendered="\n".join(captured.output)
        self.assertIn("131030",rendered)
        self.assertNotIn("771112233",rendered)

    def test_whatsapp_language_selection_does_not_subscribe(self):
        from apps.alerts.models import AlertRecipient
        phone="263770001000"
        first=self._post_whatsapp(self._meta([self._text_message(phone,"hi","wamid.PREF1")]))
        self.assertEqual(first.data["replies"][0]["reply"]["type"],"button")
        self._post_whatsapp(self._meta([self._text_message(phone,"shona","wamid.PREF2")]))
        recipient=AlertRecipient.objects.get(phone_number=phone)
        self.assertEqual(recipient.preferred_language,"sn")
        self.assertFalse(recipient.is_active)
        self.assertIsNone(recipient.consent_at)

    def test_whatsapp_webhook_saves_a_report_and_replies_in_both_languages(self):
        for index,language in enumerate(("en","sn")):
            response=self._menu_report(f"26377000999{index}","I1",5,f"wamid.ANTS{index}",language)
            self.assertIn("Thank you" if language=="en" else "Maita basa",response.data["replies"][0]["reply"])
            report=IksReport.objects.get(whatsapp_message_id=f"wamid.ANTS{index}")
            self.assertEqual((report.indicator.code,report.confidence,report.language),("I1",5,language))
            self.assertNotIn(f"26377000999{index}",str(response.data))

    def test_whatsapp_cloud_api_payload_is_accepted(self):
        response=self._menu_report("263771000000","I3",3,"wamid.FROGS1")
        self.assertTrue(response.data["replies"][0]["saved"])
        self.assertEqual(IksReport.objects.get().source,"whatsapp")

    def test_focal_person_page_requires_a_coordinator(self):
        payload = {
            "indicator_code": "R1",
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
        self.assertEqual(created.data["indicator"]["code"], "R1")

    def test_two_reports_raise_review_priority_without_becoming_an_alert(self):
        from apps.alerts.models import Alert

        from .models import Indicator

        indicator = Indicator.objects.get(code="R1")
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
        response=self._post_whatsapp(self._meta([self._text_message("263771234567","menu","wamid.SIGOK")]))
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.data["replies"][0]["action"],"menu")
        self.assertFalse(response.data["replies"][0]["saved"])

    def test_bad_or_missing_signature_returns_403(self):
        payload = self._meta(
            [self._text_message("263771234567", "R1 4", "wamid.SIGBAD")]
        )
        missing = self._post_whatsapp(payload, signature=None)
        self.assertEqual(missing.status_code, status.HTTP_403_FORBIDDEN)
        bad = self._post_whatsapp(payload, signature="sha256=" + ("ab" * 32))
        self.assertEqual(bad.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(IksReport.objects.count(), 0)

    @override_settings(WHATSAPP_APP_SECRET="", DEBUG=False)
    def test_unset_secret_rejects_posts_when_debug_is_false(self):
        response = self._post_whatsapp(
            self._meta([self._text_message("263771234567", "R1 4", "wamid.NOSECRET")]),
            signature="sha256=" + ("cd" * 32),
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(IksReport.objects.count(), 0)

    @override_settings(WHATSAPP_APP_SECRET="", DEBUG=True)
    def test_unset_secret_allows_posts_when_debug_is_true(self):
        with self.assertLogs("apps.iks.services", level="WARNING") as captured:
            response = self._post_whatsapp(
                self._meta([self._text_message("263771234567", "R1 4", "wamid.DEBUGOK")]),
                signature=None,
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(IksReport.objects.count(), 0)
        self.assertTrue(any("WHATSAPP_APP_SECRET is unset" in line for line in captured.output))

    def test_valid_text_report_is_saved(self):
        self._menu_report("263770001111","R1",4,"wamid.TEXT1")
        report=IksReport.objects.get()
        self.assertEqual((report.indicator.code,report.confidence,report.whatsapp_message_id),("R1",4,"wamid.TEXT1"))
        self.assertEqual(report.reporter_phone_hash,hash_phone("263770001111"))

    def test_media_only_without_a_download_is_still_saved_for_review(self):
        """A photo with no caption is an unclassified report, not a help reply.

        Downloading the file needs Meta. This test leaves the token blank so
        the bytes are skipped, and the report is still kept.
        """

        from apps.iks.trusted import grant_trusted_reporter
        grant_trusted_reporter("+263770002222")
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
        self.assertIn("R1 4", reply)
        self.assertIn("Tumirai", reply)

    def test_unrecognised_text_reshows_main_menu(self):
        from apps.alerts.models import AlertRecipient
        AlertRecipient.objects.create(phone_number="263770004444",preferred_language="en")
        response=self._post_whatsapp(self._meta([self._text_message("263770004444","this is not a report","wamid.JUNK1")]))
        self.assertEqual(response.data["replies"][0]["reply"]["type"],"list")
        self.assertFalse(response.data["replies"][0]["saved"])
        self.assertEqual(IksReport.objects.count(),0)

    def test_sandbox_body_is_ignored_when_debug_is_false(self):
        response = self._post_whatsapp(
            {"from": "263770005555", "text": "R1 4", "phone": "263770005555"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["replies"], [])
        self.assertEqual(IksReport.objects.count(), 0)

    def test_same_wamid_sent_twice_creates_one_report(self):
        self._menu_report("263770006666","I3",5,"wamid.ONCE")
        payload=self._meta([self._text_message("263770006666","confirm:send","wamid.ONCE")])
        second=self._post_whatsapp(payload)
        self.assertEqual(second.data["replies"],[])
        self.assertEqual(IksReport.objects.count(),1)

    def test_two_confident_reports_within_12_hours_raise_corroboration(self):
        from apps.alerts.models import Alert
        self._menu_report("263770007777","R1",3,"wamid.CORRO1")
        self._menu_report("263770008888","I1",4,"wamid.CORRO2")
        summary=corroboration()
        self.assertEqual(summary["qualifying_reporter_count"],2)
        self.assertEqual(summary["min_confidence"],3)
        self.assertEqual(Alert.objects.count(),0)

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



