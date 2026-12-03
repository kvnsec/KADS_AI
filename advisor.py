"""Offline, rules-based sensor advisor for KADS AI.

This is transparent local analysis, not a cloud LLM or a trained ML model.
It avoids making crop-specific nutrient claims without calibrated sensor units
and configured growing targets.
"""
from __future__ import annotations

from datetime import datetime, timezone
from statistics import mean
from typing import Any


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _unit(value: Any) -> str:
    return str(value or "unknown").strip().lower().replace(" ", "")


def _trend(rows: list[dict[str, Any]], field: str, unit_field: str) -> dict[str, Any] | None:
    usable = [r for r in rows if isinstance(r.get(field), (int, float))]
    if len(usable) < 3:
        return None
    units = {_unit(r.get(unit_field)) for r in usable[-10:]}
    if len(units) != 1 or "unknown" in units:
        return None
    values = [float(r[field]) for r in usable[-10:]]
    first = mean(values[: max(1, len(values) // 2)])
    second = mean(values[len(values) // 2 :])
    change = second - first
    threshold = max(2.0, abs(first) * 0.05)
    if change > threshold:
        direction = "rising"
    elif change < -threshold:
        direction = "falling"
    else:
        direction = "stable"
    return {"direction": direction, "change": round(change, 2), "unit": next(iter(units))}


def build_ai_overview(
    readings: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    stale_after_seconds: int = 2400,
) -> dict[str, Any]:
    generated_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if not readings:
        return {
            "status": "awaiting_data",
            "severity": "info",
            "title": "Waiting for the first sensor reading",
            "analysis": "KADS AI is ready, but no sensor readings have been saved yet. Once the ESP32 publishes data, the advisor will check freshness, water level and TDS trends.",
            "recommendations": [
                "Check that the ESP32 is connected to the same network and publishes JSON to the kads/sensors MQTT topic.",
                "Confirm that the Raspberry Pi MQTT broker is running and receiving messages.",
            ],
            "checks": [],
            "sample_count": 0,
            "generated_at": generated_at.isoformat(timespec="seconds"),
        }

    latest = readings[-1]
    checks: list[dict[str, str]] = []
    recommendations: list[str] = []
    severity_rank = {"info": 0, "success": 1, "warning": 2, "critical": 3}
    overall = "success"

    def add_check(level: str, title: str, message: str, recommendation: str | None = None) -> None:
        nonlocal overall
        checks.append({"severity": level, "title": title, "message": message})
        if severity_rank.get(level, 0) > severity_rank.get(overall, 0):
            overall = level
        if recommendation:
            recommendations.append(recommendation)

    sample_time = _parse_timestamp(latest.get("timestamp"))
    age_seconds: int | None = None
    if sample_time:
        age_seconds = max(0, int((generated_at - sample_time).total_seconds()))
        if age_seconds > stale_after_seconds:
            add_check(
                "warning",
                "Sensor data is stale",
                f"The newest reading is {age_seconds} seconds old. Live analysis may not reflect the current reservoir condition.",
                "Check ESP32 Wi-Fi, MQTT connectivity and the sensor publishing interval.",
            )
        else:
            add_check("success", "Sensor feed is recent", f"The latest reading arrived {age_seconds} seconds ago.")
    else:
        add_check(
            "warning",
            "Reading timestamp is invalid",
            "The newest database record has no readable timestamp, so its freshness cannot be confirmed.",
            "Check the device clock and the timestamp written by the MQTT service.",
        )

    level = latest.get("water_level")
    level_unit = _unit(latest.get("water_level_unit"))
    if isinstance(level, (int, float)):
        level = float(level)
        if level_unit in {"percent", "%", "pct"}:
            if not 0 <= level <= 100:
                add_check(
                    "warning", "Water-level value is outside 0–100%",
                    f"The latest value is {level:g}%. It is not treated as a valid percentage.",
                    "Check the ESP32 calibration endpoints and send water_level_unit as 'percent' only when the value is calibrated.",
                )
            elif level <= 20:
                add_check(
                    "critical", "Reservoir level is very low",
                    f"The latest calibrated water-level reading is {level:g}%.",
                    "Inspect the reservoir and refill it as appropriate for the growing system.",
                )
            elif level <= 35:
                add_check(
                    "warning", "Reservoir level is getting low",
                    f"The latest calibrated water-level reading is {level:g}%.",
                    "Plan a reservoir top-up and keep checking the level.",
                )
            else:
                add_check("success", "Reservoir level reading is in range", f"The latest calibrated reading is {level:g}%. This is a monitoring check, not a crop-specific target.")
        else:
            add_check(
                "warning", "Water-level calibration is unverified",
                f"The device reports {level:g} ({level_unit}). KADS AI will not interpret this as a percentage.",
                "Calibrate the water-level sensor against the actual reservoir and publish a percentage, or label the value as 'adc'.",
            )
    else:
        add_check("warning", "Water-level data is missing", "No water-level value was included in the newest reading.", "Check the water-level sensor wiring and the ESP32 MQTT payload.")

    tds = latest.get("tds")
    tds_unit = _unit(latest.get("tds_unit"))
    if isinstance(tds, (int, float)):
        tds = float(tds)
        trend = _trend(readings, "tds", "tds_unit")
        if tds_unit in {"ppm", "mg/l", "mgl"}:
            if tds < 0:
                add_check("warning", "TDS reading is invalid", f"The latest TDS value is {tds:g} ppm.", "Check sensor calibration and electrical connections.")
            elif trend and trend["direction"] == "rising":
                add_check("info", "TDS trend is rising", f"Recent TDS readings have increased by about {trend['change']:g} ppm between the recent sample groups.", "Compare the trend with your nutrient mix and top-up records; do not adjust nutrients from one reading alone.")
            elif trend and trend["direction"] == "falling":
                add_check("info", "TDS trend is falling", f"Recent TDS readings have decreased by about {abs(trend['change']):g} ppm between the recent sample groups.", "Check whether recent water additions or plant uptake explain the change, and verify with a calibrated meter.")
            elif trend:
                add_check("success", "TDS trend is relatively stable", "The latest group of TDS readings is not changing substantially.")
            else:
                add_check("info", "TDS reading recorded", f"Latest calibrated TDS reading: {tds:g} ppm. A nutrient-strength judgement is disabled until crop-specific target limits are configured.", "Calibrate the TDS sensor against a trusted meter and set suitable target limits for the crop and nutrient formula.")
        else:
            add_check(
                "warning", "TDS calibration is unverified",
                f"The device reports {tds:g} ({tds_unit}). This is not treated as ppm.",
                "Calibrate the TDS sensor and publish ppm, or explicitly label the raw reading as 'adc'.",
            )
    else:
        add_check("warning", "TDS data is missing", "No TDS value was included in the newest reading.", "Check the TDS sensor wiring and the ESP32 MQTT payload.")

    if len(readings) < 3:
        add_check("info", "Building a sensor baseline", f"Only {len(readings)} reading(s) are stored. Trend analysis becomes more useful after several readings have been collected.")

    if overall == "success":
        title = "No immediate sensor warning detected"
        status = "healthy"
        analysis = "The latest sensor feed is recent and the available calibrated readings are not triggering the advisor's warning rules. Continue monitoring; this is not a guarantee of plant health."
    elif overall == "critical":
        title = "An issue needs attention"
        status = "attention_required"
        analysis = "The latest readings triggered a high-priority check. Review the findings below and verify the physical reservoir before making changes."
    elif overall == "warning":
        title = "Review the latest sensor conditions"
        status = "review"
        analysis = "KADS AI found a data-quality or reservoir condition that should be checked. Review the recommendations and verify the readings at the reservoir."
    else:
        title = "Sensor observations available"
        status = "observing"
        analysis = "KADS AI has analysed the latest sensor readings. No configured warning threshold was crossed, but continue collecting data to build a reliable baseline."

    return {
        "status": status,
        "severity": overall,
        "title": title,
        "analysis": analysis,
        "recommendations": recommendations,
        "checks": checks,
        "sample_count": len(readings),
        "latest_timestamp": latest.get("timestamp"),
        "age_seconds": age_seconds,
        "generated_at": generated_at.isoformat(timespec="seconds"),
    }
