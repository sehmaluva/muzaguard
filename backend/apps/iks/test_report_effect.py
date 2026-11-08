from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Profile
from apps.core.phone_crypto import hash_phone
from apps.forecasting.models import RiskAssessment
from apps.iks.models import IksReport, Indicator
from apps.iks.services import corroboration, explain_report_effect


class DistinctReporterTests(APITestCase):
    def setUp(self):
        self.viewer = get_user_model().objects.create_user(username="effect_reader", password="ViewerPassword123!")
        Profile.objects.update_or_create(user=self.viewer, defaults={"role": Profile.ROLE_VIEWER})
        self.indicator = Indicator.objects.get(code="river_muddy")
        self.now = timezone.now()

    def _report(self, phone, confidence=4, ward="ward_1", minutes_ago=5, indicator=True, audio=""):
        report = IksReport(
            indicator=self.indicator if indicator else None,
            source=IksReport.SOURCE_WHATSAPP,
            location=Point(31.05, -16.4, srid=4326),
            reported_at=self.now - timedelta(minutes=minutes_ago),
            confidence=confidence,
            ward=ward,
            media_type="audio" if audio else "none",
            audio_review=audio,
            raw_message="river muddy",
        )
        if phone:
            report.set_reporter_phone(phone)
        report.save()
        return report

    def test_same_person_and_cross_channel_count_once(self):
        first = self._report("+263770030001")
        self._report("0770030001", minutes_ago=3)
        self._report("263770030001", minutes_ago=2)
        summary = corroboration(self.now, ward="ward_1")
        self.assertEqual(summary["qualifying_reporter_count"], 1)
        self.assertEqual(summary["priority"], "noted")
        self.assertEqual(hash_phone("+263770030001"), hash_phone("0770030001"))
        repeat = explain_report_effect(IksReport.objects.exclude(pk=first.pk).first(), self.now)
        self.assertEqual(repeat["current_eligibility"], "does_not_count")
        self.assertIn("duplicate_reporter", [item["code"] for item in repeat["blocking_reasons"]])

    def test_two_people_with_the_same_sign_can_qualify(self):
        self._report("+263770030011")
        self._report("+263770030012")
        summary = corroboration(self.now, ward="ward_1")
        self.assertEqual(summary["qualifying_reporter_count"], 2)
        self.assertEqual(summary["priority"], "noted")
        self.assertFalse(summary["risk_adjusted"])
        self.assertEqual(len(summary["qualifying_report_ids"]), 2)

    def test_low_confidence_old_reports_other_wards_and_missing_identity_do_not_count(self):
        self._report("+263770030021", confidence=2)
        self._report("+263770030022", minutes_ago=13 * 60)
        self._report("+263770030023", ward="other")
        missing = self._report("", ward="ward_1")
        summary = corroboration(self.now, ward="ward_1")
        self.assertEqual(summary["qualifying_reporter_count"], 0)
        self.assertEqual(summary["priority"], "noted")
        effect = explain_report_effect(missing, self.now)
        self.assertEqual(effect["current_eligibility"], "does_not_count")
        self.assertIn("missing_identity", [item["code"] for item in effect["blocking_reasons"]])
        other = explain_report_effect(IksReport.objects.get(ward="other"), self.now)
        self.assertNotIn(other["current_eligibility"], ("raised",))

    def test_boundary_includes_the_start_of_the_window(self):
        inside = self._report("+263770030031", minutes_ago=12 * 60)
        outside = self._report("+263770030032", minutes_ago=12 * 60 + 1)
        self.assertEqual(explain_report_effect(inside, self.now)["current_eligibility"], "counts")
        outside_effect = explain_report_effect(outside, self.now)
        self.assertIn("outside_window", [item["code"] for item in outside_effect["blocking_reasons"]])

    def test_unreviewed_audio_does_not_count(self):
        report = self._report("+263770030041", audio="awaiting")
        effect = explain_report_effect(report, self.now)
        self.assertEqual(effect["current_eligibility"], "does_not_count")
        self.assertIn("unreviewed_audio", [item["code"] for item in effect["blocking_reasons"]])

    def test_opening_marks_read_once_and_separates_history_from_eligibility(self):
        report = self._report("+263770030051")
        report.submitted_at = self.now - timedelta(minutes=30)
        report.save(update_fields=["submitted_at"])
        other = self._report("+263770030052")
        RiskAssessment.objects.create(
            device_id="GAUGE",
            status="rate_of_rise",
            sensor_risk_level="normal",
            risk_level="moderate",
            corroboration_applied=True,
            contributing_report_ids=[report.pk, other.pk],
            explanation="Raised.",
        )
        token = RefreshToken.for_user(self.viewer).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        first = self.client.post(f"/api/iks/reports/{report.pk}/read/")
        second = self.client.post(f"/api/iks/reports/{report.pk}/read/")
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(first.data["read_at"], second.data["read_at"])
        self.assertEqual(first.data["effect"]["current_eligibility"], "counts")
        self.assertEqual(first.data["effect"]["historical"][0]["sensor_level"], "normal")
        self.assertEqual(first.data["effect"]["historical"][0]["resulting_level"], "moderate")
        self.assertTrue(first.data["effect"]["historical"][0]["step_applied"])
        self.assertEqual(first.data["effect"]["historical"][0]["rule"], "historical_step")
        self.assertIn("no longer used", first.data["effect"]["historical"][0]["rule_note"])
        self.assertIn("does not change the sensor risk", first.data["effect"]["summary"])
        self.assertIsNotNone(first.data["submitted_at"])
        self.assertNotIn("+263770030051", str(first.data))

    def test_manual_audio_review_is_required_before_a_voice_note_can_count(self):
        audio = self._report("+263770030071", audio="awaiting")
        self.assertEqual(explain_report_effect(audio, self.now)["current_eligibility"], "does_not_count")
        token = RefreshToken.for_user(self.viewer).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        denied = self.client.post(
            f"/api/iks/reports/{audio.pk}/review-audio/",
            {"indicator_code": "river_muddy", "confidence": 4},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        coordinator = get_user_model().objects.create_user(username="audio_coord", password="ViewerPassword123!")
        Profile.objects.update_or_create(user=coordinator, defaults={"role": Profile.ROLE_RESCUE_COORDINATOR})
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(coordinator).access_token}")
        reviewed = self.client.post(
            f"/api/iks/reports/{audio.pk}/review-audio/",
            {"indicator_code": "river_muddy", "confidence": 4},
            format="json",
        )
        self.assertEqual(reviewed.status_code, status.HTTP_200_OK)
        self.assertEqual(reviewed.data["audio_review"], "classified")
        audio.refresh_from_db()
        self.assertEqual(explain_report_effect(audio, self.now)["current_eligibility"], "counts")
        text = self._report("+263770030072")
        refused = self.client.post(
            f"/api/iks/reports/{text.pk}/review-audio/",
            {"decision": "not_a_sign"},
            format="json",
        )
        self.assertEqual(refused.status_code, status.HTTP_409_CONFLICT)
        rejected = self._report("+263770030073", audio="awaiting")
        cleared = self.client.post(
            f"/api/iks/reports/{rejected.pk}/review-audio/",
            {"decision": "not_a_sign"},
            format="json",
        )
        self.assertEqual(cleared.status_code, status.HTTP_200_OK)
        rejected.refresh_from_db()
        self.assertEqual(rejected.audio_review, "not_a_sign")
        self.assertIsNone(rejected.indicator_id)
        self.assertEqual(corroboration(self.now, ward="ward_1")["qualifying_reporter_count"] >= 1, True)

    def test_detail_requires_a_dashboard_user(self):
        report = self._report("+263770030061")
        response = self.client.post(f"/api/iks/reports/{report.pk}/read/")
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
