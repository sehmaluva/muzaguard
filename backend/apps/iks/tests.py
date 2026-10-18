from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Profile

from .models import IksReport
from .phones import hash_phone
from .services import corroboration, seed_indicators


class IksReportingTests(APITestCase):
    def setUp(self):
        seed_indicators()
        self.coordinator = self._user("focal", Profile.ROLE_RESCUE_COORDINATOR)
        self.viewer = self._user("reader", Profile.ROLE_VIEWER)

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
        self.assertIn(b"river", welcome.content.lower())

        confidence = self.client.post("/api/iks/ussd/", {"text": "1", "phoneNumber": phone})
        self.assertIn(b"1-5", confidence.content)

        confirm = self.client.post("/api/iks/ussd/", {"text": "1*4", "phoneNumber": phone})
        self.assertIn(b"Hongu", confirm.content)

        done = self.client.post("/api/iks/ussd/", {"text": "1*4*1", "phoneNumber": phone})
        self.assertTrue(done.content.startswith(b"END"))
        report = IksReport.objects.get()
        self.assertEqual(report.source, IksReport.SOURCE_USSD)
        self.assertEqual(report.confidence, 4)
        self.assertEqual(report.reporter_phone_hash, hash_phone(phone))
        self.assertNotIn(phone, report.reporter_phone_hash)
        self.assertEqual(report.location, Point(31.05, -16.40, srid=4326))

    def test_whatsapp_webhook_saves_a_report_and_replies_in_both_languages(self):
        response = self.client.post(
            "/api/iks/whatsapp/",
            {"from": "263770009999", "text": "ants_moving 5 -16.41 31.02"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        reply = response.data["replies"][0]["reply"]
        self.assertIn("Masvosve", reply)
        self.assertIn("Ants moving", reply)
        report = IksReport.objects.get()
        self.assertEqual(report.source, IksReport.SOURCE_WHATSAPP)
        self.assertEqual(report.location, Point(31.02, -16.41, srid=4326))
        self.assertEqual(report.reporter_phone_hash, hash_phone("263770009999"))
        self.assertNotIn("263770009999", str(response.data))

    def test_whatsapp_cloud_api_payload_is_accepted(self):
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {"from": "263771000000", "text": {"body": "frogs_calling 3"}}
                                ]
                            }
                        }
                    ]
                }
            ]
        }
        response = self.client.post("/api/iks/whatsapp/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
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
        for confidence in (3, 4):
            IksReport.objects.create(
                indicator=indicator,
                source=IksReport.SOURCE_WHATSAPP,
                location=Point(31.05, -16.40, srid=4326),
                reported_at=now - timedelta(minutes=10),
                confidence=confidence,
            )
        summary = corroboration(now)
        self.assertEqual(summary["priority"], "raised")
        self.assertEqual(Alert.objects.count(), 0)

    def test_verify_token_challenge(self):
        response = self.client.get(
            "/api/iks/whatsapp/",
            {"hub.mode": "subscribe", "hub.verify_token": "muzaguard-dev", "hub.challenge": "abc123"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.content, b"abc123")
