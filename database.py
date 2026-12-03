"""SQLite persistence for KADS AI.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("KADS_DATABASE_PATH", BASE_DIR / "database" / "kads_ai.db"))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DB_PATH), timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 15000")
    return connection


def _columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}


def initialize_database() -> None:
    """Create tables and safely add metadata columns to existing databases."""
    with get_connection() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute(
            """CREATE TABLE IF NOT EXISTS sensor_readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                tds REAL,
                water_level REAL,
                water_temperature REAL,
                ph REAL,
                source TEXT NOT NULL DEFAULT 'unknown'
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS system_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                message TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'info'
            )"""
        )

        # Older KADS AI databases did not record units. Do not silently claim
        # that old values are ppm or percent; mark their units as unverified.
        columns = _columns(connection, "sensor_readings")
        if "tds_unit" not in columns:
            connection.execute(
                "ALTER TABLE sensor_readings ADD COLUMN tds_unit TEXT NOT NULL DEFAULT 'unknown'"
            )
        if "water_level_unit" not in columns:
            connection.execute(
                "ALTER TABLE sensor_readings ADD COLUMN water_level_unit TEXT NOT NULL DEFAULT 'unknown'"
            )

        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_sensor_timestamp ON sensor_readings(timestamp)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_timestamp ON system_events(timestamp)"
        )


def save_sensor_reading(
    *,
    tds: float | None = None,
    water_level: float | None = None,
    tds_unit: str = "ppm",
    water_level_unit: str = "percent",
    water_temperature: float | None = None,
    ph: float | None = None,
    source: str = "unknown",
    timestamp: str | None = None,
) -> int:
    """Persist one sensor payload and return its database row ID."""
    stamp = timestamp or utc_now()
    with get_connection() as connection:
        cursor = connection.execute(
            """INSERT INTO sensor_readings
               (timestamp, tds, water_level, water_temperature, ph, source,
                tds_unit, water_level_unit)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                stamp,
                tds,
                water_level,
                water_temperature,
                ph,
                str(source or "unknown")[:40],
                str(tds_unit or "unknown")[:20],
                str(water_level_unit or "unknown")[:20],
            ),
        )
        return int(cursor.lastrowid)


def get_sensor_history(limit: int = 100) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 1000))
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM sensor_readings ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def get_latest_sensor_reading() -> dict[str, Any] | None:
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM sensor_readings ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return dict(row) if row else None


def get_system_events(limit: int = 50) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 500))
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM system_events ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]


def save_system_event(event_type: str, message: str, severity: str = "info") -> int:
    severity = severity if severity in {"info", "warning", "critical"} else "info"
    with get_connection() as connection:
        cursor = connection.execute(
            """INSERT INTO system_events (timestamp, event_type, message, severity)
               VALUES (?, ?, ?, ?)""",
            (utc_now(), str(event_type)[:80], str(message)[:500], severity),
        )
        return int(cursor.lastrowid)


def get_database_stats() -> dict[str, int]:
    with get_connection() as connection:
        readings = connection.execute("SELECT COUNT(*) FROM sensor_readings").fetchone()[0]
        events = connection.execute("SELECT COUNT(*) FROM system_events").fetchone()[0]
    return {"readings": int(readings), "events": int(events)}


def get_sensor_summary(limit: int = 1000) -> dict[str, dict[str, float | int | None]]:
    rows = get_sensor_history(limit)
    result: dict[str, dict[str, float | int | None]] = {}
    for field in ("tds", "water_level"):
        values = [float(row[field]) for row in rows if row.get(field) is not None]
        result[field] = {
            "count": len(values),
            "latest": round(values[-1], 2) if values else None,
            "average": round(sum(values) / len(values), 2) if values else None,
            "minimum": round(min(values), 2) if values else None,
            "maximum": round(max(values), 2) if values else None,
        }
    return result
