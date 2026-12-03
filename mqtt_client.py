"""MQTT subscriber that stores ESP32 sensor payloads in SQLite."""
from __future__ import annotations

import json
import logging
import math
import os
from typing import Any

import paho.mqtt.client as mqtt

from database import save_sensor_reading, save_system_event

LOGGER = logging.getLogger("kads.mqtt")
BROKER = os.environ.get("KADS_MQTT_BROKER", "localhost")
PORT = int(os.environ.get("KADS_MQTT_PORT", "1883"))
TOPIC = os.environ.get("KADS_MQTT_TOPIC", "kads/sensors")
KEEPALIVE = int(os.environ.get("KADS_MQTT_KEEPALIVE", "60"))
DEFAULT_TDS_UNIT = os.environ.get("KADS_DEFAULT_TDS_UNIT", "unknown")
DEFAULT_WATER_UNIT = os.environ.get("KADS_DEFAULT_WATER_LEVEL_UNIT", "unknown")

_client: mqtt.Client | None = None


def _number(payload: dict[str, Any], name: str) -> float | None:
    value = payload.get(name)
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{name} cannot be a boolean")
    result = float(value)
    if not math.isfinite(result) or not (-100000 <= result <= 100000):
        raise ValueError(f"{name} must be finite and within accepted limits")
    return result


def _reason_code_is_success(reason_code: Any) -> bool:
    """Compare Paho v2 ReasonCode without coercing it to int.

    Paho's ReasonCode supports comparison with the numeric MQTT reason code.
    Keeping the comparison also makes this callback easy to test with a stub.
    """
    return reason_code == 0


def on_connect(client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
    if _reason_code_is_success(reason_code):
        LOGGER.info("Connected to MQTT broker %s:%s; subscribing to %s", BROKER, PORT, TOPIC)
        client.subscribe(TOPIC, qos=0)
        save_system_event("mqtt_connected", f"Connected to MQTT broker and subscribed to {TOPIC}.", "info")
    else:
        LOGGER.error("MQTT connection rejected: %s", reason_code)


def on_disconnect(client: mqtt.Client, userdata: Any, disconnect_flags: Any, reason_code: Any, properties: Any = None) -> None:
    if not _reason_code_is_success(reason_code):
        LOGGER.warning("MQTT disconnected: %s; automatic reconnect will be attempted", reason_code)


def on_message(client: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
    try:
        payload = json.loads(message.payload.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Payload must be a JSON object")
        tds = _number(payload, "tds")
        water_level = _number(payload, "water_level")
        water_temperature = _number(payload, "water_temperature")
        ph = _number(payload, "ph")
        if all(value is None for value in (tds, water_level, water_temperature, ph)):
            raise ValueError("Payload contains no recognised sensor values")

        save_sensor_reading(
            tds=tds,
            water_level=water_level,
            water_temperature=water_temperature,
            ph=ph,
            tds_unit=str(payload.get("tds_unit") or DEFAULT_TDS_UNIT),
            water_level_unit=str(payload.get("water_level_unit") or DEFAULT_WATER_UNIT),
            source="mqtt",
        )
        LOGGER.debug("Saved ESP32 sensor message from %s", message.topic)
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        LOGGER.warning("Ignored invalid MQTT sensor payload: %s", exc)
        save_system_event("mqtt_payload_error", str(exc), "warning")
    except Exception:
        LOGGER.exception("Unexpected error while saving an MQTT sensor payload")


def start_mqtt() -> mqtt.Client:
    """Start in the background; the Flask website stays online if broker is down."""
    global _client
    if _client is not None:
        return _client

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=os.environ.get("KADS_MQTT_CLIENT_ID", "kads_ai_dashboard"),
        clean_session=True,
    )
    username = os.environ.get("KADS_MQTT_USERNAME")
    password = os.environ.get("KADS_MQTT_PASSWORD")
    if username:
        client.username_pw_set(username, password or None)
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.connect_async(BROKER, PORT, KEEPALIVE)
    client.loop_start()
    _client = client
    LOGGER.info("MQTT client started; connecting to %s:%s", BROKER, PORT)
    return client


def stop_mqtt() -> None:
    global _client
    if _client is not None:
        _client.loop_stop()
        _client.disconnect()
        _client = None
