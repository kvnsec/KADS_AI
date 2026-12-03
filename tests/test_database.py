import sqlite3
import tempfile
import unittest
from pathlib import Path

import database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_dir.name) / "kads_test.db"

    def tearDown(self):
        database.DB_PATH = self.original_path
        self.temp_dir.cleanup()

    def test_create_save_and_read_sensor_history(self):
        database.initialize_database()
        row_id = database.save_sensor_reading(
            tds=825, water_level=67, tds_unit="ppm",
            water_level_unit="percent", source="mqtt"
        )
        self.assertGreater(row_id, 0)
        latest = database.get_latest_sensor_reading()
        self.assertEqual(latest["tds"], 825)
        self.assertEqual(latest["water_level_unit"], "percent")
        self.assertEqual(database.get_database_stats()["readings"], 1)

    def test_old_database_is_migrated_without_losing_rows(self):
        with sqlite3.connect(database.DB_PATH) as connection:
            connection.execute("""CREATE TABLE sensor_readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL,
                tds REAL, water_level REAL, water_temperature REAL, ph REAL,
                source TEXT DEFAULT 'unknown'
            )""")
            connection.execute(
                "INSERT INTO sensor_readings (timestamp, tds, water_level) VALUES (?, ?, ?)",
                ("2026-12-03T00:00:00+00:00", 700, 50)
            )
        database.initialize_database()
        latest = database.get_latest_sensor_reading()
        self.assertEqual(latest["tds"], 700)
        self.assertEqual(latest["tds_unit"], "unknown")
        self.assertEqual(latest["water_level_unit"], "unknown")


if __name__ == "__main__":
    unittest.main()
