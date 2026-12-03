"""Static checks that keep the ESP32 sketch aligned with the Pi MQTT contract."""
from pathlib import Path
import unittest


SKETCH = Path(__file__).resolve().parents[1] / "hardware" / "esp32" / "KADS_AI_ESP32" / "KADS_AI_ESP32.ino"


class FirmwareContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SKETCH.read_text(encoding="utf-8")

    def test_topic_and_sensor_fields_match_pi_receiver(self):
        self.assertIn('static const char *MQTT_TOPIC = "kads/sensors";', self.source)
        self.assertIn('\\"tds\\":%u', self.source)
        self.assertIn('\\"water_level\\":%.2f', self.source)
        self.assertIn('\\"tds_unit\\":\\"adc\\"', self.source)
        self.assertIn('\\"water_level_unit\\":\\"%s\\"', self.source)

    def test_no_pump_control(self):
        self.assertNotIn("pump", self.source.lower())

    def test_water_level_sensor_is_power_cycled_with_external_switch(self):
        self.assertIn("PIN_WATER_POWER_SWITCH = 26", self.source)
        self.assertIn("30UL * 60UL * 1000UL", self.source)
        self.assertIn("setWaterSensorPower(true)", self.source)
        self.assertIn("setWaterSensorPower(false)", self.source)
        self.assertIn("PUBLISH_RETRY_INTERVAL_MS = 5000", self.source)

    def test_default_water_calibration_is_disabled(self):
        self.assertIn("WATER_EMPTY_ADC = -1", self.source)
        self.assertIn("WATER_FULL_ADC = -1", self.source)


if __name__ == "__main__":
    unittest.main()
