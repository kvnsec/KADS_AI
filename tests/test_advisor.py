import unittest
from datetime import datetime, timezone, timedelta

from advisor import build_ai_overview


class AdvisorTests(unittest.TestCase):
    def stamp(self, seconds_ago=0):
        return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()

    def test_empty_history_waits_for_data(self):
        result = build_ai_overview([])
        self.assertEqual(result["status"], "awaiting_data")
        self.assertEqual(result["sample_count"], 0)

    def test_low_calibrated_water_level_is_critical(self):
        result = build_ai_overview([{
            "timestamp": self.stamp(), "tds": 800, "tds_unit": "ppm",
            "water_level": 15, "water_level_unit": "percent"
        }])
        self.assertEqual(result["severity"], "critical")
        self.assertTrue(any("very low" in check["title"].lower() for check in result["checks"]))

    def test_raw_adc_is_not_mistaken_for_percent_or_ppm(self):
        result = build_ai_overview([{
            "timestamp": self.stamp(), "tds": 1650, "tds_unit": "adc",
            "water_level": 1970, "water_level_unit": "adc"
        }])
        titles = " ".join(check["title"] for check in result["checks"]).lower()
        self.assertIn("calibration is unverified", titles)
        self.assertNotIn("very low", titles)

    def test_30_minute_sample_is_fresh_under_default_schedule(self):
        result = build_ai_overview([{
            "timestamp": self.stamp(1800), "tds": 800, "tds_unit": "ppm",
            "water_level": 60, "water_level_unit": "percent"
        }])
        self.assertFalse(any("stale" in check["title"].lower() for check in result["checks"]))

    def test_old_sensor_record_is_flagged_stale(self):
        result = build_ai_overview([{
            "timestamp": self.stamp(3600), "tds": 800, "tds_unit": "ppm",
            "water_level": 60, "water_level_unit": "percent"
        }])
        self.assertTrue(any("stale" in check["title"].lower() for check in result["checks"]))

    def test_tds_trend_is_detected(self):
        readings = []
        for index, value in enumerate([500, 510, 520, 560, 580, 600]):
            readings.append({
                "timestamp": self.stamp(6 - index), "tds": value,
                "tds_unit": "ppm", "water_level": 70,
                "water_level_unit": "percent"
            })
        result = build_ai_overview(readings)
        self.assertTrue(any("TDS trend is rising" in check["title"] for check in result["checks"]))


if __name__ == "__main__":
    unittest.main()
