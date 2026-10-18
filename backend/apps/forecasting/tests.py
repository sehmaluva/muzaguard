from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Profile
from apps.sensors.models import SensorReading

from .decision import assess_flood_risk
from .fallback import rate_of_rise_assessment
from .model import FloodForecastModel
from .uncertainty import estimate_confidence


class ForecastingTests(APITestCase):
    def _reading(self, device_id, recorded_at, water, rainfall=10.0, soil=60.0, flags=None):
        return SensorReading.objects.create(
            device_id=device_id,
            location=Point(31.456, -16.123, srid=4326),
            water_level_cm=water,
            rainfall_mm=rainfall,
            soil_moisture_pct=soil,
            data_quality_flags=flags or {},
            recorded_at=recorded_at,
        )

    def test_complete_recent_readings_use_ml_prediction(self):
        base = timezone.now() - timedelta(minutes=10)
        for index, water in enumerate((55.0, 58.0, 62.0)):
            self._reading("ML-001", base + timedelta(minutes=index * 5), water)

        assessment = assess_flood_risk("ML-001")

        self.assertEqual(assessment.status, "ml_prediction")
        self.assertIn(assessment.risk_level, {"low", "moderate", "high"})
        self.assertGreaterEqual(assessment.confidence, 0.6)
        self.assertEqual(len(assessment.based_on_reading_ids), 3)

    def test_degraded_readings_use_rate_of_rise_fallback(self):
        base = timezone.now() - timedelta(minutes=10)
        for offset, water in ((0, 10.0), (5, 30.0), (10, 60.0)):
            self._reading(
                "FALLBACK-001",
                base + timedelta(minutes=offset),
                water,
                rainfall=None,
                soil=None,
                flags={"water_level_valid": False},
            )

        assessment = assess_flood_risk("FALLBACK-001")

        self.assertEqual(assessment.status, "fallback")
        self.assertEqual(assessment.risk_level, "high")
        self.assertLess(assessment.confidence, 0.6)

    def test_no_readings_return_unknown(self):
        assessment = assess_flood_risk("MISSING-001")

        self.assertEqual(assessment.status, "unknown")
        self.assertIsNone(assessment.risk_level)
        self.assertIsNone(assessment.confidence)
        self.assertEqual(assessment.based_on_reading_ids, [])

    def test_confidence_is_lower_for_sparse_or_invalid_data(self):
        base = timezone.now() - timedelta(minutes=10)
        complete = [
            self._reading("QUALITY-001", base + timedelta(minutes=i * 5), 40 + i)
            for i in range(3)
        ]
        sparse = [
            self._reading(
                "QUALITY-002",
                base,
                40,
                rainfall=None,
                soil=None,
                flags={"water_level_valid": False},
            )
        ]

        model = FloodForecastModel()
        complete_confidence = estimate_confidence(complete, model.predict(complete))
        sparse_confidence = estimate_confidence(sparse, model.predict(sparse))

        self.assertLess(sparse_confidence, complete_confidence)

    @override_settings(
        FORECASTING_RATE_MODERATE_CM_PER_MIN=0.2,
        FORECASTING_RATE_HIGH_CM_PER_MIN=0.5,
    )
    def test_rate_of_rise_uses_configured_thresholds(self):
        base = timezone.now() - timedelta(minutes=5)
        readings = [
            self._reading("RATE-001", base, 10.0),
            self._reading("RATE-001", base + timedelta(minutes=5), 11.5),
        ]

        self.assertEqual(rate_of_rise_assessment(readings).risk_level, "moderate")

    def test_assessment_endpoint_requires_authentication(self):
        response = self.client.get(reverse("forecasting:assessment", args=["API-001"]))

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_assessment_endpoint_accepts_viewer_token(self):
        user = get_user_model().objects.create_user(
            username="forecast_viewer", password="ViewerPassword123!"
        )
        Profile.objects.update_or_create(user=user, defaults={"role": Profile.ROLE_VIEWER})
        refresh = RefreshToken.for_user(user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")

        response = self.client.get(reverse("forecasting:assessment", args=["API-002"]))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "unknown")
        self.assertIsNone(response.data["risk_level"])


class LightGBMExplanationTests(APITestCase):
    def test_higher_water_scores_above_low_water_and_names_every_feature(self):
        from .lightgbm_model import explain

        low = explain(
            water_level_cm=15,
            rainfall_mm=0,
            rate_cm_per_min=-0.05,
            soil_moisture_pct=20,
        )
        high = explain(
            water_level_cm=130,
            rainfall_mm=40,
            rate_cm_per_min=1.4,
            soil_moisture_pct=95,
        )
        self.assertGreater(high["probability"], low["probability"])
        self.assertEqual(
            {item["feature"] for item in high["explanations"]},
            {"water_level_cm", "rainfall_mm", "rate_cm_per_min", "soil_moisture_pct"},
        )
