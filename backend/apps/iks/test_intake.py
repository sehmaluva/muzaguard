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
        self.assertEqual(extract_confidence("the river is muddy and rising"), 3)

    def test_english_phrase_maps_to_one_indicator(self):
        self.assertEqual(
            match_indicator_codes("the river is muddy and rising"),
            ["river_muddy"],
        )

    def test_shona_phrase_maps_to_frogs(self):
        self.assertEqual(
            match_indicator_codes("matatya achichema zvisina mwero"),
            ["frogs_calling"],
        )

    def test_punctuation_and_accents_are_ignored(self):
        self.assertEqual(
            match_indicator_codes("The rivér is muddy, and rising!"),
            ["river_muddy"],
        )

    def test_labelled_confidence_wins_over_another_digit(self):
        text = "I saw 2 hippos leaving confidence 5"
        self.assertEqual(extract_confidence(text), 5)
        self.assertEqual(match_indicator_codes(text), ["hippos_leaving"])

    def test_shona_confidence_label(self):
        text = "matatya achichema chivimbo 4"
        self.assertEqual(extract_confidence(text), 4)
        self.assertEqual(match_indicator_codes(text), ["frogs_calling"])

    def test_several_signs_in_one_sentence(self):
        self.assertEqual(
            match_indicator_codes("frogs are calling and the river is muddy"),
            ["frogs_calling", "river_muddy"],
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

    def test_free_text_is_stored_with_the_matched_indicator_and_raw_words(self):
        response = self._post_whatsapp(
            self._meta(
                [self._text("263771110000", "the river is muddy and rising", "wamid.MUD1")]
            )
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["replies"][0]["saved"])
        report = IksReport.objects.get()
        self.assertEqual(report.indicator.code, "river_muddy")
        self.assertEqual(report.confidence, DEFAULT_FREE_TEXT_CONFIDENCE)
        self.assertEqual(report.raw_message, "the river is muddy and rising")
        self.assertEqual(
            list(report.matched_indicators.values_list("code", flat=True)),
            ["river_muddy"],
        )
        self.assertEqual(response.data["replies"][0]["report"]["classification"], "classified")

    def test_shona_free_text_and_a_labelled_confidence(self):
        response = self._post_whatsapp(
            self._meta(
                [
                    self._text(
                        "263771110001",
                        "matatya achichema zvisina mwero chivimbo 4",
                        "wamid.FROGSN",
                    )
                ]
            )
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        report = IksReport.objects.get()
        self.assertEqual(report.indicator.code, "frogs_calling")
        self.assertEqual(report.confidence, 4)
        self.assertIn("matatya achichema zvisina mwero", report.raw_message)

    def test_code_format_still_requires_a_valid_confidence(self):
        bad = self._post_whatsapp(
            self._meta([self._text("263771110002", "river_muddy 9", "wamid.BADCONF")])
        )
        self.assertEqual(bad.status_code, status.HTTP_200_OK)
        self.assertFalse(bad.data["replies"][0]["saved"])
        self.assertEqual(IksReport.objects.count(), 0)
        self.assertIn("river_muddy 4", bad.data["replies"][0]["reply"])

        good = self._post_whatsapp(
            self._meta([self._text("263771110003", "river_muddy 4", "wamid.GOODCONF")])
        )
        self.assertTrue(good.data["replies"][0]["saved"])
        report = IksReport.objects.get()
        self.assertEqual(report.indicator.code, "river_muddy")
        self.assertEqual(report.confidence, 4)

    def test_unclassified_reports_do_not_corroborate(self):
        first = self._post_whatsapp(
            self._meta([self._text("263771110004", "ants moving to higher ground", "wamid.ANT1")])
        )
        second = self._post_whatsapp(
            self._meta([self._text("263771110005", "the river is muddy and rising", "wamid.MUD2")])
        )
        noise = self._post_whatsapp(
            self._meta([self._text("263771110006", "good morning from the market", "wamid.NOISE")])
        )
        self.assertTrue(first.data["replies"][0]["saved"])
        self.assertTrue(second.data["replies"][0]["saved"])
        self.assertTrue(noise.data["replies"][0]["saved"])
        self.assertEqual(IksReport.objects.filter(indicator__isnull=True).count(), 1)
        IksReport.objects.exclude(indicator__isnull=True).update(ward="ward_1")
        summary = corroboration()
        self.assertEqual(summary["priority"], "raised")
        self.assertEqual(summary["qualifying_report_count"], 2)
        self.assertNotIn(
            IksReport.objects.get(whatsapp_message_id="wamid.NOISE").pk,
            summary["report_ids"],
        )

    def test_one_sentence_can_match_two_indicators(self):
        response = self._post_whatsapp(
            self._meta(
                [
                    self._text(
                        "263771110007",
                        "frogs are calling and the river is muddy",
                        "wamid.BOTH1",
                    )
                ]
            )
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        report = IksReport.objects.get()
        self.assertEqual(
            list(report.matched_indicators.order_by("code").values_list("code", flat=True)),
            ["frogs_calling", "river_muddy"],
        )
        self.assertIn(report.indicator.code, {"frogs_calling", "river_muddy"})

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
                        "caption": "the river is muddy and rising",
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
        self.assertEqual(report.indicator.code, "river_muddy")
        self.assertEqual(report.raw_message, "the river is muddy and rising")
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
        self.assertIn("river_muddy 4", response.data["replies"][0]["reply"])

    def test_same_image_wamid_is_not_stored_twice(self):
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
        self._post_whatsapp(
            self._meta([self._text("263771110012", "the river is muddy and rising", "wamid.READ1")])
        )
        self._post_whatsapp(
            self._meta([self._text("263771110013", "ants moving to higher ground", "wamid.READ2")])
        )
        self.client.credentials()
        denied = self.client.get("/api/iks/reports/unread-count/")
        self.assertIn(denied.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

        self._auth(self.viewer)
        before = self.client.get("/api/iks/reports/unread-count/")
        self.assertEqual(before.status_code, status.HTTP_200_OK)
        self.assertEqual(before.data["unread_count"], 2)

        report = IksReport.objects.get(whatsapp_message_id="wamid.READ1")
        marked = self.client.post(f"/api/iks/reports/{report.pk}/read/")
        self.assertEqual(marked.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(marked.data["read_at"])
        self.assertEqual(marked.data["read_by"], self.viewer.pk)
        report.refresh_from_db()
        self.assertIsNotNone(report.read_at)

        after = self.client.get("/api/iks/reports/unread-count/")
        self.assertEqual(after.data["unread_count"], 1)

        again = self.client.post(f"/api/iks/reports/{report.pk}/read/")
        self.assertEqual(again.data["read_at"], marked.data["read_at"])
        self.assertEqual(self.client.get("/api/iks/reports/unread-count/").data["unread_count"], 1)

    def test_onboarding_notice_on_whatsapp_sms_and_ussd(self):
        english_required = (
            "MuzaGuard",
            "Chadereka Ward 1",
            "coordinator",
            "English",
            "what you see",
            "1-5",
            "photo",
            "voice",
            "encrypted",
            "masked",
            "not shared",
            "admin",
            "STOP",
            "KANZURA",
            "registered",
        )
        shona_required = (
            "MuzaGuard",
            "Chadereka Ward 1",
            "murongi",
            "ChiShona",
            "zvamunoona",
            "1-5",
            "mufananidzo",
            "izwi",
            "yakavanzika",
            "yakafukidzwa",
            "haishambadzwi",
            "Admin",
            "STOP",
            "KANZURA",
        )

        self.assertEqual(
            whatsapp_registration_notice("en"),
            "\n\n".join(sms_registration_parts("en")),
        )
        self.assertEqual(
            whatsapp_registration_notice("sn"),
            "\n\n".join(sms_registration_parts("sn")),
        )

        def walk_whatsapp(phone, starter, language_choice, prefix):
            steps = [starter, language_choice, "Tendai Moyo", "1", "Mapurazi", "1", "1"]
            replies = []
            for index, body in enumerate(steps):
                response = self._post_whatsapp(
                    self._meta([self._text(phone, body, f"{prefix}.{index}")])
                )
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                replies.append(response.data["replies"][0]["reply"])
            return replies

        english_replies = walk_whatsapp("263771110014", "register", "1", "wamid.ONB1")
        shona_replies = walk_whatsapp("263771110015", "nyoresa", "2", "wamid.ONB2")
        english_notice = "\n".join(english_replies)
        shona_notice = "\n".join(shona_replies)
        live_english = tuple(
            "Ward 1 Chadereka" if phrase == "Chadereka Ward 1" else phrase for phrase in english_required
        )
        live_shona = tuple(
            "Ward 1 Chadereka" if phrase == "Chadereka Ward 1" else phrase for phrase in shona_required
        )
        for phrase in live_english:
            self.assertIn(phrase.casefold(), english_notice.casefold())
        for phrase in live_shona:
            self.assertIn(phrase.casefold(), shona_notice.casefold())
        self.assertIn(privacy_notice_sentence("en"), english_replies[5])
        self.assertIn(iks_instruction_sentence("en"), english_replies[6])
        self.assertIn("Tendai Moyo", english_replies[6])
        self.assertIn(privacy_notice_sentence("sn"), shona_replies[5])
        self.assertIn(iks_instruction_sentence("sn"), shona_replies[6])
        self.assertEqual(
            AlertRecipient.objects.get(phone_number="+263771110014").preferred_language,
            AlertRecipient.LANG_ENGLISH,
        )
        self.assertEqual(
            AlertRecipient.objects.get(phone_number="+263771110015").preferred_language,
            AlertRecipient.LANG_SHONA,
        )
        self.assertEqual(
            AlertRecipient.objects.get(phone_number="+263771110014").registration_status,
            AlertRecipient.STATUS_COMPLETE,
        )

        for language, required in ((AlertRecipient.LANG_ENGLISH, english_required), (AlertRecipient.LANG_SHONA, shona_required)):
            screens = ussd_registration_screens(language)
            self.assertEqual(len(screens), 3)
            joined = "\n".join(screens).casefold()
            for screen in screens:
                self.assertLessEqual(len(screen), USSD_SCREEN_LIMIT)
            # The short END screen does not repeat every sentence. The
            # screens together do.
            for phrase in required:
                if phrase == "registered":
                    self.assertIn("registered", joined)
                else:
                    self.assertIn(phrase.casefold(), joined)
            self.assertTrue(screens[-1].startswith("END"))

        for part in sms_registration_parts("en"):
            self.assertLessEqual(len(part), SMS_PART_LIMIT)
        for part in sms_registration_parts("sn"):
            self.assertLessEqual(len(part), SMS_PART_LIMIT)

        sms_bad = self.client.post(
            "/api/alerts/sms/incoming/",
            {"from": "0771110001", "text": "REGISTER"},
            format="json",
        )
        self.assertEqual(sms_bad.status_code, status.HTTP_200_OK)
        self.assertEqual(sms_bad.data["action"], "register_invalid")
        self.assertIn("REG Tendai Moyo, Ward 1, Mapurazi village", sms_bad.data["reply"])
        self.assertIn(privacy_notice_sentence("en"), sms_bad.data["reply"])
        self.assertFalse(AlertRecipient.objects.filter(phone_number="+263771110001").exists())

        sms_en = self.client.post(
            "/api/alerts/sms/incoming/",
            {"from": "0771110001", "text": "REG Tendai Moyo, Ward 1, Mapurazi village"},
            format="json",
        )
        sms_sn = self.client.post(
            "/api/alerts/sms/incoming/",
            {"from": "0771110002", "text": "NYORESA Rudo Dube, Ward 1, Mapurazi village, sabhuku"},
            format="json",
        )
        self.assertEqual(sms_en.status_code, status.HTTP_200_OK)
        self.assertEqual(sms_sn.status_code, status.HTTP_200_OK)
        self.assertIn("Tendai Moyo", sms_en.data["reply"])
        self.assertIn("Mapurazi", sms_en.data["reply"])
        self.assertIn("means you accept", sms_en.data["reply"].lower())
        self.assertIn(privacy_notice_sentence("en"), sms_en.data["reply"])
        self.assertIn(privacy_notice_sentence("sn"), sms_sn.data["reply"])
        self.assertEqual(
            AlertRecipient.objects.get(phone_number="+263771110002").community_role,
            "village_head",
        )
        self.assertEqual(
            AlertRecipient.objects.get(phone_number="+263771110002").preferred_language,
            AlertRecipient.LANG_SHONA,
        )

        name_prompt = self.client.post(
            "/api/iks/ussd/",
            {"text": "1*1", "phoneNumber": "+263771110016"},
        )
        privacy = self.client.post(
            "/api/iks/ussd/",
            {"text": "1*1*Tendai Moyo*1*Mapurazi*1", "phoneNumber": "+263771110016"},
        )
        done = self.client.post(
            "/api/iks/ussd/",
            {"text": "1*1*Tendai Moyo*1*Mapurazi*1*1", "phoneNumber": "+263771110016"},
        )
        self.assertTrue(name_prompt.content.startswith(b"CON"))
        self.assertTrue(privacy.content.startswith(b"CON"))
        self.assertEqual(privacy.content.decode(), ussd_privacy_screen("en"))
        self.assertTrue(done.content.startswith(b"END"))
        self.assertLessEqual(len(name_prompt.content), USSD_SCREEN_LIMIT)
        self.assertLessEqual(len(privacy.content), USSD_SCREEN_LIMIT)
        self.assertLessEqual(len(done.content), USSD_SCREEN_LIMIT)
        self.assertIn(b"Tendai Moyo", done.content)
        self.assertIn(b"STOP", done.content)
        self.assertIn(b"KANZURA", done.content)
        finished = AlertRecipient.objects.get(phone_number="+263771110016")
        self.assertTrue(finished.is_active)
        self.assertEqual(finished.registration_status, AlertRecipient.STATUS_COMPLETE)
        self.assertEqual(finished.ward, "ward_1")
        self.assertEqual(finished.village, "Mapurazi")

    def test_sms_free_text_uses_the_same_matcher(self):
        response = self.client.post(
            "/api/alerts/sms/incoming/",
            {"from": "0771110003", "text": "the river is muddy and rising"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["action"], "report")
        report = IksReport.objects.get()
        self.assertEqual(report.indicator.code, "river_muddy")
        self.assertEqual(report.confidence, 3)
        self.assertEqual(report.raw_message, "the river is muddy and rising")
