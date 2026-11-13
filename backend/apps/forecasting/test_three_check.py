from datetime import datetime, timezone as dt_timezone

from django.test import SimpleTestCase

from apps.forecasting.three_check import classify, in_flood_season


class ThreeCheckTests(SimpleTestCase):
    def test_two_danger_readings_are_emergency_outside_flood_season(self):
        moment = datetime(2026, 7, 1, tzinfo=dt_timezone.utc)
        result = classify([18, 26, 27], trusted_report=False, moment=moment)
        self.assertEqual(result["level"], "emergency")
        self.assertTrue(result["checks"]["water_level"]["met"])
        self.assertFalse(result["flood_season"])

    def test_a_single_spike_is_not_a_rising_trend(self):
        moment = datetime(2026, 7, 1, tzinfo=dt_timezone.utc)
        result = classify([10, 18, 12], trusted_report=True, moment=moment)
        self.assertFalse(result["checks"]["rising_trend"]["met"])
        self.assertEqual(result["level"], "normal")

    def test_watch_in_flood_season_is_warning(self):
        moment = datetime(2026, 12, 1, tzinfo=dt_timezone.utc)
        self.assertTrue(in_flood_season(moment))
        result = classify([21, 22], trusted_report=False, moment=moment)
        self.assertEqual(result["checks"]["water_level"]["band"], "watch")
        self.assertEqual(result["level"], "warning")
        self.assertEqual(result["confidence"], "raised")
