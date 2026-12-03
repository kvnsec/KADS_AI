# ESP32 to KADS AI: MQTT contract

- Broker: Mosquitto on the Raspberry Pi LAN address, port `1883` from the ESP32.
- Flask subscriber: connects to `localhost:1883` from the Raspberry Pi itself.
- Topic: `kads/sensors`.
- Payload: UTF-8 JSON object.
- Required: at least one recognised numeric sensor field.
- Sensor fields: `tds`, `water_level`, optional `water_temperature`, optional `ph`.
- Unit fields: `tds_unit`, `water_level_unit`.

The supplied ESP32 firmware sends a payload shaped like this before calibration:

```json
{
  "device": "KADS_AI_ESP32",
  "tds": 1650,
  "tds_unit": "adc",
  "water_level": 1976.0,
  "water_level_unit": "adc"
}
```

The values above are examples only. The real payload contains the readings sampled by the ESP32 at boot and then every 30 minutes. The water-level sensor is powered only during its sample window; the TDS conditioner remains on regulated 3.3 V. The firmware can send water level as `percent` only after the empty and full reservoir ADC reference points have been measured and entered into the sketch. The TDS field remains `adc` until TDS calibration has been completed.

KADS AI stores each accepted message in SQLite with `source='mqtt'` and a Raspberry Pi UTC receipt timestamp. The dashboard allows up to 40 minutes after the most recent MQTT reading before marking the ESP32 disconnected, matching the 30-minute sampling schedule.

The receiver ignores extra metadata fields such as `device`, so future firmware diagnostics can be added without breaking the current sensor schema.
