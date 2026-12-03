"""KADS AI local hydroponics dashboard (Flask backend)."""
from __future__ import annotations

import logging
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request

from advisor import build_ai_overview
from database import (
    get_database_stats,
    get_latest_sensor_reading,
    get_sensor_history,
    get_sensor_summary,
    get_system_events,
    initialize_database,
    save_sensor_reading,
    save_system_event,
)

APP_STARTED = time.monotonic()
BASE_DIR = Path(__file__).resolve().parent
LOG_LEVEL = os.environ.get("KADS_LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
LOGGER = logging.getLogger("kads.app")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024
app.config["JSON_SORT_KEYS"] = False

initialize_database()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)
        return result.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _format_uptime(seconds: float) -> dict[str, int | str]:
    total = max(0, int(seconds))
    days, remainder = divmod(total, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, secs = divmod(remainder, 60)
    return {
        "days": days,
        "hours": hours,
        "minutes": minutes,
        "seconds": secs,
        "display": f"{days}d {hours:02}h {minutes:02}m",
    }


def _pi_uptime_seconds() -> float:
    try:
        return float(Path("/proc/uptime").read_text(encoding="ascii").split()[0])
    except (OSError, ValueError, IndexError):
        return 0.0


def _serializable_number(value: Any) -> float | None:
    return round(float(value), 2) if isinstance(value, (int, float)) else None


@app.after_request
def _security_and_cache_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/")
def dashboard():
    return render_template("index.html")


@app.route("/api/health")
def health():
    try:
        stats = get_database_stats()
        return jsonify({"ok": True, "database": "connected", "stats": stats})
    except Exception:
        LOGGER.exception("Health check failed")
        return jsonify({"ok": False, "database": "error"}), 503


@app.route("/api/status")
def status():
    latest = get_latest_sensor_reading()
    now = _utc_now()
    last_sensor_update = latest.get("timestamp") if latest else None
    reading_time = _parse_timestamp(last_sensor_update)
    age = max(0, int((now - reading_time).total_seconds())) if reading_time else None
    timeout = max(15, int(os.environ.get("KADS_ESP32_TIMEOUT_SECONDS", "2400")))
    source = latest.get("source", "unknown") if latest else "unknown"
    controller_seen = bool(latest and age is not None and age <= timeout and source == "mqtt")

    try:
        database_status = "connected" if get_database_stats() is not None else "unknown"
    except Exception:
        database_status = "error"

    return jsonify({
        "system": "KADS AI",
        "server": "online",
        "database": database_status,
        "esp32": "connected" if controller_seen else "disconnected",
        "tds": _serializable_number(latest.get("tds")) if latest else None,
        "tds_unit": latest.get("tds_unit", "unknown") if latest else "unknown",
        "water_level": _serializable_number(latest.get("water_level")) if latest else None,
        "water_level_unit": latest.get("water_level_unit", "unknown") if latest else "unknown",
        "source": source,
        "last_sensor_update": last_sensor_update,
        "sensor_age_seconds": age,
        "pi_uptime": _format_uptime(_pi_uptime_seconds()),
        "app_uptime": _format_uptime(time.monotonic() - APP_STARTED),
        "last_updated": now.isoformat(timespec="seconds"),
    })


@app.route("/api/sensors", methods=["POST"])
def receive_sensor_data():
    """Optional HTTP ingestion endpoint; MQTT remains the main ESP32 path."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Send a JSON object."}), 400

    allowed = {"tds", "water_level", "water_temperature", "ph"}
    if not any(field in data for field in allowed):
        return jsonify({"error": "At least one recognised sensor field is required."}), 400

    try:
        values: dict[str, float | None] = {}
        for field in allowed:
            value = data.get(field)
            if value is None:
                values[field] = None
            elif isinstance(value, bool):
                raise ValueError(f"{field} must be numeric")
            else:
                number = float(value)
                if not math.isfinite(number) or not (-100000 <= number <= 100000):
                    raise ValueError(f"{field} must be finite and within accepted limits")
                values[field] = number

        reading_id = save_sensor_reading(
            tds=values["tds"],
            water_level=values["water_level"],
            water_temperature=values["water_temperature"],
            ph=values["ph"],
            tds_unit=str(data.get("tds_unit") or os.environ.get("KADS_DEFAULT_TDS_UNIT", "unknown")),
            water_level_unit=str(data.get("water_level_unit") or os.environ.get("KADS_DEFAULT_WATER_LEVEL_UNIT", "unknown")),
            source="api",
        )
        return jsonify({"success": True, "reading_id": reading_id}), 201
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/history")
def history():
    try:
        limit = request.args.get("limit", default=100, type=int)
        if limit is None or limit < 1:
            return jsonify({"error": "limit must be a positive integer"}), 400
        readings = get_sensor_history(min(limit, 1000))
        return jsonify({"available": bool(readings), "count": len(readings), "readings": readings})
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid history limit."}), 400


@app.route("/api/analytics")
def analytics():
    stats = get_database_stats()
    summary = get_sensor_summary(1000)
    return jsonify({"count": stats["readings"], "summary": summary})


@app.route("/api/ai/overview")
def ai_overview():
    readings = get_sensor_history(30)
    stale_after = max(30, int(os.environ.get("KADS_AI_STALE_SECONDS", "2400")))
    return jsonify(build_ai_overview(readings, stale_after_seconds=stale_after))


@app.route("/api/events")
def events():
    limit = request.args.get("limit", default=50, type=int)
    if limit is None or limit < 1:
        return jsonify({"error": "limit must be a positive integer"}), 400
    return jsonify({"events": get_system_events(min(limit, 100))})


@app.route("/api/events", methods=["POST"])
def create_event():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Send a JSON object."}), 400
    event_type = data.get("event_type")
    message = data.get("message")
    severity = data.get("severity", "info")
    if not isinstance(event_type, str) or not event_type.strip():
        return jsonify({"error": "event_type is required."}), 400
    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "message is required."}), 400
    if severity not in {"info", "warning", "critical"}:
        return jsonify({"error": "severity must be info, warning or critical."}), 400
    event_id = save_system_event(event_type.strip(), message.strip(), severity)
    return jsonify({"success": True, "event_id": event_id}), 201


@app.route("/api/alerts")
def alerts():
    readings = get_sensor_history(30)
    analysis = build_ai_overview(readings, stale_after_seconds=max(30, int(os.environ.get("KADS_AI_STALE_SECONDS", "2400"))))
    dynamic_alerts = [
        {
            "title": check["title"],
            "message": check["message"],
            "severity": check["severity"],
            "timestamp": analysis.get("generated_at"),
        }
        for check in analysis.get("checks", [])
        if check.get("severity") in {"warning", "critical"}
    ]
    recent_events = get_system_events(10)
    event_alerts = [
        {
            "title": str(event.get("event_type", "System event")).replace("_", " ").title(),
            "message": event.get("message", ""),
            "severity": event.get("severity", "info"),
            "timestamp": event.get("timestamp"),
        }
        for event in recent_events
    ]
    combined = (dynamic_alerts + event_alerts)[:20]
    return jsonify({"alerts": combined, "count": len(combined)})


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify({"error": "Request body is too large."}), 413


@app.errorhandler(404)
def not_found(_error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "API endpoint not found."}), 404
    return "Page not found", 404


def start_background_services() -> None:
    enabled = os.environ.get("KADS_MQTT_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}
    if not enabled:
        LOGGER.info("MQTT is disabled by KADS_MQTT_ENABLED")
        return
    try:
        from mqtt_client import start_mqtt
        start_mqtt()
    except Exception:
        # The dashboard and local advisor must remain usable when MQTT is down.
        LOGGER.exception("Could not start MQTT client; Flask will continue without live sensor updates")


if __name__ == "__main__":
    start_background_services()
    app.run(
        host=os.environ.get("KADS_HOST", "0.0.0.0"),
        port=int(os.environ.get("KADS_PORT", "5000")),
        debug=False,
        threaded=True,
    )
