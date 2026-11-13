"""Free-text matching, WhatsApp media, onboarding notices, and unread reports."""

import json
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from apps.alerts.models import AlertRecipient
from apps.core.models import Profile
from apps.core.onboarding import (
    SMS_PART_LIMIT,
    USSD_SCREEN_LIMIT,
    iks_instruction_sentence,
    privacy_notice_sentence,
    sms_registration_parts,
    ussd_privacy_screen,
    ussd_registration_screens,
    whatsapp_registration_notice,
)
from apps.iks.keywords import (
    DEFAULT_FREE_TEXT_CONFIDENCE,
    extract_confidence,
    match_indicator_codes,
)
from apps.iks.models import IksMedia, IksReport
from apps.iks.services import corroboration, seed_indicators, sign_whatsapp_body

WHATSAPP_TEST_SECRET = "test-whatsapp-app-secret"


class KeywordRuleTests(SimpleTestCase):
    def test_default_confidence_is_three_when_no_number_is_present(self):
        self.assertEqual(DEFAULT_FREE_TEXT_CONFIDENCE, 3)
        self.assertEqual(extract_confidence("river above tree marks"), 3)

    def test_english_phrase_maps_to_one_indicator(self):
        self.assertEqual(
            match_indicator_codes("river above tree marks"),
            ["R1"],
        )

    def test_shona_phrase_maps_to_frogs(self):
        self.assertEqual(
            match_indicator_codes("matatya achirira usiku"),
            ["I3"],
        )

    def test_punctuation_and_accents_are_ignored(self):
        self.assertEqual(
            match_indicator_codes("Rivér above tree marks!"),
            ["R1"],
        )

    def test_labelled_confidence_wins_over_another_digit(self):
        text = "I saw 2 black birds fly fast to hills confidence 5"
        self.assertEqual(extract_confidence(text), 5)
        self.assertEqual(match_indicator_codes(text), ["B5"])

    def test_shona_confidence_label(self):
        text = "matatya achirira usiku chivimbo 4"
        self.assertEqual(extract_confidence(text), 4)
        self.assertEqual(match_indicator_codes(text), ["I3"])

    def test_several_signs_in_one_sentence(self):
        self.assertEqual(
            match_indicator_codes("frogs calling at night and river above tree marks"),
            ["I3", "R1"],
        )

    def test_unknown_words_match_nothing(self):
        self.assertEqual(match_indicator_codes("this is not a report"), [])


@override_settings(
    WHATSAPP_APP_SECRET=WHATSAPP_TEST_SECRET,
    WHATSAPP_VERIFY_TOKEN="muzaguard-dev",
    WHATSAPP_ACCESS_TOKEN="test-token",
    WHATSAPP_API_VERSION="v21.0",
)
class IntakeApiTests(APITestCase):
    def setUp(self):
        seed_indicators()
        self.coordinator = self._user("focal2", Profile.ROLE_RESCUE_COORDINATOR)
        self.viewer = self._user("reader2", Profile.ROLE_VIEWER)

    def _user(self, username, role):
        user = get_user_model().objects.create_user(username=username, password="Pass12345!")
        Profile.objects.update_or_create(user=user, defaults={"role": role})
        return user

    def _auth(self, user):
        from rest_framework_simplejwt.tokens import RefreshToken

        token = RefreshToken.for_user(user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _post_whatsapp(self, payload):
        raw = json.dumps(payload).encode("utf-8")
        return self.client.post(
            "/api/iks/whatsapp/",
            data=raw,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=sign_whatsapp_body(raw, WHATSAPP_TEST_SECRET),
        )

    def _meta(self, messages):
        return {
            "object": "whatsapp_business_account",
            "entry": [{"changes": [{"value": {"messages": messages}}]}],
        }

    def _text(self, phone, body, message_id):
        return {
            "from": phone,
            "id": message_id,
            "timestamp": "1710000000",
            "type": "text",
            "text": {"body": body},
        }

    def test_literature_phrase_matcher_for_sms_and_photo_captions(self):
        from .services import interpret_observation
        indicators,confidence,location,kind=interpret_observation("river above tree marks")
        self.assertEqual([i.code for i in indicators],["R1"])
        self.assertEqual(confidence,3)
        self.assertEqual(kind,"keywords")

    def test_shona_free_text_and_a_labelled_confidence(self):
        from .services import interpret_observation
        indicators,confidence,location,kind=interpret_observation("matatya achirira usiku chivimbo 4")
        self.assertEqual([i.code for i in indicators],["I3"])
        self.assertEqual(confidence,4)

    def test_code_format_still_requires_a_valid_confidence(self):
        from .services import interpret_observation,ReportError
        with self.assertRaises(ReportError):interpret_observation("R1 9")
        indicators,confidence,location,kind=interpret_observation("R1 4")
        self.assertEqual(indicators[0].code,"R1")
        self.assertEqual(confidence,4)

    def test_unclassified_reports_do_not_corroborate(self):
        from .services import create_report
        from .models import Indicator
        create_report(indicator=Indicator.objects.get(code="I1"),source="ussd",confidence=3,phone="263771110004")
        create_report(indicator=Indicator.objects.get(code="R1"),source="whatsapp",confidence=4,phone="263771110005")
        noise=create_report(indicator=None,source="whatsapp",confidence=3,phone="263771110006",raw_message="unclassified photo")
        summary=corroboration()
        self.assertEqual(summary["support_count"],2)
        self.assertNotIn(noise.pk,summary["report_ids"])

    def test_one_sentence_can_match_two_indicators(self):
        from .services import interpret_observation
        indicators,confidence,location,kind=interpret_observation("frogs calling at night and river above tree marks")
        self.assertEqual([i.code for i in indicators],["I3","R1"])

    def _fake_graph(self, media_id, payload, mime):
        meta = json.dumps(
            {
                "url": f"https://lookaside.example/{media_id}",
                "mime_type": mime,
                "file_size": len(payload),
            }
        ).encode("utf-8")

        class FakeResponse:
            def __init__(self, body, content_type):
                self._body = body
                self.headers = {"Content-Type": content_type}

            def read(self, _limit=-1):
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def urlopen(request, timeout=20):
            self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
            self.assertLessEqual(timeout, 20)
            url = request.full_url
            if url == f"https://graph.facebook.com/v21.0/{media_id}":
                return FakeResponse(meta, "application/json")
            if url == f"https://lookaside.example/{media_id}":
                return FakeResponse(payload, mime)
            raise AssertionError(url)

        return urlopen

    def test_whatsapp_image_is_downloaded_and_served_only_to_dashboard_users(self):
        from apps.iks.trusted import grant_trusted_reporter
        grant_trusted_reporter("+263771110008")
        image = b"\xff\xd8\xff\xd9"
        payload = self._meta(
            [
                {
                    "from": "263771110008",
                    "id": "wamid.IMG1",
                    "timestamp": "1710000000",
                    "type": "image",
                    "image": {
                        "id": "media-img-1",
                        "mime_type": "image/jpeg",
                        "caption": "river above tree marks",
                    },
                }
            ]
        )
        with patch(
            "apps.iks.whatsapp_media.urllib.request.urlopen",
            side_effect=self._fake_graph("media-img-1", image, "image/jpeg"),
        ):
            response = self._post_whatsapp(payload)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("photo", response.data["replies"][0]["reply"].lower())
        report = IksReport.objects.get()
        self.assertEqual(report.indicator.code, "R1")
        self.assertEqual(report.raw_message, "river above tree marks")
        stored = IksMedia.objects.get(report=report)
        self.assertEqual(bytes(stored.data), image)
        self.assertEqual(stored.content_type, "image/jpeg")
        self.assertLessEqual(stored.size, 10 * 1024 * 1024)
        self.assertNotIn("lookaside.example", str(response.data))

        media_path = f"/api/iks/reports/{report.pk}/media/{stored.pk}/"
        self.client.credentials()
        hidden = self.client.get(media_path)
        self.assertIn(hidden.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

        self._auth(self.viewer)
        shown = self.client.get(media_path)
        self.assertEqual(shown.status_code, status.HTTP_200_OK)
        self.assertEqual(shown.content, image)
        self.assertEqual(shown["Content-Type"], "image/jpeg")
        self.assertEqual(shown["Cache-Control"], "private, no-store")

    def test_whatsapp_voice_note_without_caption_is_unclassified_audio(self):
        from apps.iks.trusted import grant_trusted_reporter
        grant_trusted_reporter("+263771110009")
        audio = b"OggSvoice"
        payload = self._meta(
            [
                {
                    "from": "263771110009",
                    "id": "wamid.AUD1",
                    "timestamp": "1710000000",
                    "type": "audio",
                    "audio": {"id": "media-aud-1", "mime_type": "audio/ogg"},
                }
            ]
        )
        with patch(
            "apps.iks.whatsapp_media.urllib.request.urlopen",
            side_effect=self._fake_graph("media-aud-1", audio, "audio/ogg"),
        ):
            response = self._post_whatsapp(payload)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("voice", response.data["replies"][0]["reply"].lower())
        report = IksReport.objects.get()
        self.assertIsNone(report.indicator_id)
        self.assertEqual(report.media_type, IksReport.MEDIA_AUDIO)
        stored = IksMedia.objects.get()
        self.assertEqual(bytes(stored.data), audio)
        self.assertEqual(stored.kind, IksMedia.KIND_AUDIO)
        self.assertEqual(corroboration()["report_count"], 0)

    def test_document_still_gets_help_and_is_not_saved(self):
        payload = self._meta(
            [
                {
                    "from": "263771110010",
                    "id": "wamid.DOC1",
                    "timestamp": "1710000000",
                    "type": "document",
                    "document": {"id": "media-doc-1", "mime_type": "application/pdf"},
                }
            ]
        )
        response = self._post_whatsapp(payload)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["replies"][0]["saved"])
        self.assertEqual(IksReport.objects.count(), 0)
        self.assertIn("R1 4", response.data["replies"][0]["reply"])

    def test_same_image_wamid_is_not_stored_twice(self):
        from apps.iks.trusted import grant_trusted_reporter
        grant_trusted_reporter("+263771110011")
        image = b"\xff\xd8once"
        payload = self._meta(
            [
                {
                    "from": "263771110011",
                    "id": "wamid.IMGONCE",
                    "timestamp": "1710000000",
                    "type": "image",
                    "image": {"id": "media-once", "mime_type": "image/jpeg"},
                }
            ]
        )
        opener = self._fake_graph("media-once", image, "image/jpeg")
        with patch("apps.iks.whatsapp_media.urllib.request.urlopen", side_effect=opener):
            first = self._post_whatsapp(payload)
            second = self._post_whatsapp(payload)
        self.assertEqual(first.data["replies"][0]["action"], "report")
        self.assertEqual(second.data["replies"][0]["action"], "duplicate")
        self.assertEqual(IksReport.objects.count(), 1)
        self.assertEqual(IksMedia.objects.count(), 1)

    def test_mark_as_read_reduces_the_unread_count(self):
        from .services import create_report
        from .models import Indicator
        for index,code in enumerate(("R1","I1")):
            create_report(indicator=Indicator.objects.get(code=code),source="whatsapp",confidence=4,phone=f"+26377111001{index}")
        self.client.credentials()
        self.assertIn(self.client.get("/api/iks/reports/unread-count/").status_code,(401,403))
        self._auth(self.viewer)
        self.assertEqual(self.client.get("/api/iks/reports/unread-count/").data["unread_count"],2)
        report=IksReport.objects.first()
        marked=self.client.post(f"/api/iks/reports/{report.pk}/read/")
        self.assertEqual(marked.status_code,200)
        self.assertIsNotNone(marked.data["read_at"])
        self.assertEqual(self.client.get("/api/iks/reports/unread-count/").data["unread_count"],1)
        again=self.client.post(f"/api/iks/reports/{report.pk}/read/")
        self.assertEqual(again.data["read_at"],marked.data["read_at"])

    def test_onboarding_notice_on_whatsapp_sms_and_ussd(self):
        from .menus import whatsapp_turn,ussd_turn
        for lang,phone in (("en","+263771110014"),("sn","+263771110015")):
            first=whatsapp_turn(phone,"hello")
            self.assertEqual(first["reply"]["type"],"button")
            chosen=whatsapp_turn(phone,"lang:"+lang)
            self.assertEqual(chosen["reply"]["type"],"list")
            screen=ussd_turn("",phone)
            self.assertIn("Report a sign" if lang=="en" else "Taura chiratidzo",screen)
            recipient=AlertRecipient.objects.get(phone_number=phone)
            self.assertFalse(recipient.is_active)
            self.assertIsNone(recipient.consent_at)
            self.assertEqual(whatsapp_registration_notice(lang),"\n\n".join(sms_registration_parts(lang)))
            for part in sms_registration_parts(lang):self.assertLessEqual(len(part),SMS_PART_LIMIT)
            self.assertIn(privacy_notice_sentence(lang),whatsapp_registration_notice(lang))
        # Explicit SMS registration, unlike a language choice, still includes consent.
        response=self.client.post("/api/alerts/sms/incoming/",{"from":"0771110001","text":"REG Tendai Moyo, Ward 1, Mapurazi village"},format="json")
        self.assertEqual(response.status_code,200)
        self.assertEqual(AlertRecipient.objects.get(phone_number="+263771110001").registration_status,AlertRecipient.STATUS_COMPLETE)

    def test_sms_free_text_uses_the_same_matcher(self):
        from apps.iks.trusted import grant_trusted_reporter
        grant_trusted_reporter("+263771110003")
        response = self.client.post(
            "/api/alerts/sms/incoming/",
            {"from": "0771110003", "text": "river above tree marks"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["action"], "report")
        report = IksReport.objects.get()
        self.assertEqual(report.indicator.code, "R1")
        self.assertEqual(report.confidence, 3)
        self.assertEqual(report.raw_message, "river above tree marks")
