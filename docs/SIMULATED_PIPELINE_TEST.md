# Testing without the ESP32

`tests/test_mqtt.py` passes a sample message to the MQTT handler and checks that it's saved in SQLite. It doesn't use a real broker or hardware.

## Test on the Raspberry Pi

With Mosquitto running and KADS AI subscribed to `kads/sensors`, publish a one-off raw test reading:

```bash
mosquitto_pub -h localhost -p 1883 -t kads/sensors -q 0 \
  -m '{"tds":650,"tds_unit":"adc","water_level":1976,"water_level_unit":"adc"}'
```

Then read the latest database record:

```bash
cd ~/KADS_AI
python3 - <<'PY'
from database import get_latest_sensor_reading
print(get_latest_sensor_reading())
PY
```

A successful record should show `source: 'mqtt'` and the two `adc` units. This smoke test publishes from the Raspberry Pi command line; the final hardware check must still be made using the ESP32 itself.
