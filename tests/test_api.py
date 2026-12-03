import tempfile
import unittest
from pathlib import Path

import database
try:
    from app import app
except ImportError:
    app = None


@unittest.skipIf(app is None, "Install project requirements to run Flask API tests")
class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_dir.name) / "test_kads.db"
        database.initialize_database()
        app.config.update(TESTING=True)
        self.client = app.test_client()

    def tearDown(self):
        database.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_health_and_dashboard(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        body = self.client.get("/api/health").get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["database"], "connected")

    def test_post_sensor_and_read_status_history(self):
        response = self.client.post("/api/sensors", json={
            "tds": 850, "tds_unit": "ppm",
            "water_level": 68, "water_level_unit": "percent"
        })
        self.assertEqual(response.status_code, 201)
        status = self.client.get("/api/status").get_json()
        self.assertEqual(status["tds"], 850)
        self.assertEqual(status["water_level"], 68)
        # The HTTP endpoint stores data but does not prove the ESP32 MQTT path.
        self.assertEqual(status["esp32"], "disconnected")
        history = self.client.get("/api/history").get_json()
        self.assertEqual(history["count"], 1)

    def test_advisor_analyses_sensor_values(self):
        self.client.post("/api/sensors", json={
            "tds": 900, "tds_unit": "ppm",
            "water_level": 12, "water_level_unit": "percent"
        })
        result = self.client.get("/api/ai/overview").get_json()
        self.assertEqual(result["severity"], "critical")
        self.assertTrue(result["checks"])

    def test_analytics_and_alert_routes(self):
        self.client.post("/api/sensors", json={"tds": 700, "water_level": 65})
        analytics = self.client.get("/api/analytics").get_json()
        self.assertEqual(analytics["count"], 1)
        self.assertEqual(self.client.get("/api/alerts").status_code, 200)
        self.assertEqual(self.client.get("/api/events").status_code, 200)

    def test_http_sensor_ingestion_does_not_claim_mqtt_controller_online(self):
        response = self.client.post("/api/sensors", json={
            "tds": 650, "tds_unit": "adc",
            "water_level": 1976, "water_level_unit": "adc"
        })
        self.assertEqual(response.status_code, 201)
        status = self.client.get("/api/status").get_json()
        self.assertEqual(status["source"], "api")
        self.assertEqual(status["esp32"], "disconnected")

    def test_pump_api_is_not_present(self):
        self.assertEqual(self.client.get("/api/pumps").status_code, 404)
        page = self.client.get("/").get_data(as_text=True).lower()
        self.assertNotIn("pump", page)

    def test_invalid_sensor_payload_is_rejected(self):
        response = self.client.post("/api/sensors", json={"tds": True})
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
