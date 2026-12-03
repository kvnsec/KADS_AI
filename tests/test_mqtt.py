"""Exercise the real MQTT message callback without requiring a live broker."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import database


class MQTTCallbackTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_dir.name) / "mqtt_test.db"
        database.initialize_database()

    def tearDown(self):
        database.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_esp32_payload_is_saved_as_mqtt_reading(self):
        paho = types.ModuleType("paho")
        mqtt_package = types.ModuleType("paho.mqtt")
        client_package = types.ModuleType("paho.mqtt.client")
        client_package.Client = object
        client_package.MQTTMessage = object
        client_package.CallbackAPIVersion = types.SimpleNamespace(VERSION2=2)
        mqtt_package.client = client_package
        paho.mqtt = mqtt_package

        module_path = Path(__file__).resolve().parents[1] / "mqtt_client.py"
        spec = importlib.util.spec_from_file_location("_kads_test_mqtt_client", module_path)
        mqtt_module = importlib.util.module_from_spec(spec)
        with patch.dict("sys.modules", {
            "paho": paho,
            "paho.mqtt": mqtt_package,
            "paho.mqtt.client": client_package,
        }):
            assert spec and spec.loader
            spec.loader.exec_module(mqtt_module)

        class Message:
            topic = "kads/sensors"
            payload = json.dumps({
                "tds": 650,
                "tds_unit": "adc",
                "water_level": 1976,
                "water_level_unit": "adc",
            }).encode("utf-8")

        mqtt_module.on_message(None, None, Message())
        saved = database.get_latest_sensor_reading()
        self.assertIsNotNone(saved)
        self.assertEqual(saved["tds"], 650)
        self.assertEqual(saved["tds_unit"], "adc")
        self.assertEqual(saved["water_level"], 1976)
        self.assertEqual(saved["water_level_unit"], "adc")
        self.assertEqual(saved["source"], "mqtt")

    def test_connect_callback_uses_paho_reason_code_comparison(self):
        paho = types.ModuleType("paho")
        mqtt_package = types.ModuleType("paho.mqtt")
        client_package = types.ModuleType("paho.mqtt.client")
        client_package.Client = object
        client_package.MQTTMessage = object
        client_package.CallbackAPIVersion = types.SimpleNamespace(VERSION2=2)
        mqtt_package.client = client_package
        paho.mqtt = mqtt_package

        module_path = Path(__file__).resolve().parents[1] / "mqtt_client.py"
        spec = importlib.util.spec_from_file_location("_kads_test_mqtt_client_connect", module_path)
        mqtt_module = importlib.util.module_from_spec(spec)
        with patch.dict("sys.modules", {
            "paho": paho,
            "paho.mqtt": mqtt_package,
            "paho.mqtt.client": client_package,
        }):
            assert spec and spec.loader
            spec.loader.exec_module(mqtt_module)

        class PahoReasonCode:
            def __eq__(self, other):
                return other == 0

        class RecordingClient:
            subscribed = None
            def subscribe(self, topic, qos=0):
                self.subscribed = (topic, qos)

        client = RecordingClient()
        mqtt_module.on_connect(client, None, {}, PahoReasonCode(), None)
        self.assertEqual(client.subscribed, ("kads/sensors", 0))
        events = database.get_system_events(5)
        self.assertTrue(any(event["event_type"] == "mqtt_connected" for event in events))

    def test_non_finite_sensor_data_is_rejected(self):
        paho = types.ModuleType("paho")
        mqtt_package = types.ModuleType("paho.mqtt")
        client_package = types.ModuleType("paho.mqtt.client")
        client_package.Client = object
        client_package.MQTTMessage = object
        client_package.CallbackAPIVersion = types.SimpleNamespace(VERSION2=2)
        mqtt_package.client = client_package
        paho.mqtt = mqtt_package

        module_path = Path(__file__).resolve().parents[1] / "mqtt_client.py"
        spec = importlib.util.spec_from_file_location("_kads_test_mqtt_client_nan", module_path)
        mqtt_module = importlib.util.module_from_spec(spec)
        with patch.dict("sys.modules", {
            "paho": paho, "paho.mqtt": mqtt_package, "paho.mqtt.client": client_package,
        }):
            assert spec and spec.loader
            spec.loader.exec_module(mqtt_module)

        class Message:
            topic = "kads/sensors"
            payload = b'{"tds": NaN, "tds_unit": "adc"}'

        mqtt_module.on_message(None, None, Message())
        self.assertEqual(database.get_database_stats()["readings"], 0)
        self.assertTrue(any(event["event_type"] == "mqtt_payload_error" for event in database.get_system_events()))


if __name__ == "__main__":
    unittest.main()
