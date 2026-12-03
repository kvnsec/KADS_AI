# Deployment checklist

- [ ] Back up the current `~/KADS_AI` folder and SQLite database.
- [ ] Install dependencies from `requirements.txt`.
- [ ] Review `.env` and confirm MQTT broker, topic and actual sensor units.
- [ ] Start Mosquitto and confirm the ESP32 publishes to `kads/sensors`.
- [ ] Start KADS AI with `./run.sh`.
- [ ] Open `/api/health` and verify `ok: true`.
- [ ] Open the dashboard and confirm the server is online.
- [ ] Confirm the ESP32 becomes online only after a fresh sensor message.
- [ ] Compare dashboard TDS and water-level values with the physical sensor/LCD.
- [ ] Confirm a new row appears in Analytics & History after each sensor message.
- [ ] Confirm the AI Advisor flags old or uncalibrated readings.
- [ ] Check the dashboard on a phone and desktop on the same trusted network.
- [ ] Run the simulated MQTT callback test: `python3 -m unittest tests/test_mqtt.py -v` (or run the full suite below).
- [ ] On the Raspberry Pi, publish a one-off MQTT test payload using the commands in `docs/SIMULATED_PIPELINE_TEST.md` and verify the SQLite row has `source='mqtt'`.
- [ ] Finally verify the same flow using a real ESP32 message, not only the command-line test publisher.

- [ ] Confirm the ESP32 pin constants match the physical wiring in `docs/ESP32_WIRING_AND_SETUP.md`.
- [ ] Confirm the LCD's 5 V I2C pull-ups are isolated from ESP32 GPIOs using a suitable bidirectional level shifter, unless the bus pull-ups are verified to be 3.3 V.
- [ ] Power analog sensor modules at an allowed voltage and verify neither analog output can exceed the ESP32 input limits.
- [ ] Copy `secrets.example.h` to a private `secrets.h`; do not commit it.
- [ ] Configure a reachable Mosquitto LAN listener and authentication, then set matching credentials in `secrets.h` and the Pi `.env`.
- [ ] Upload ESP32 firmware and verify the seven LCD pages and button navigation.
- [ ] Verify the water-level power MOSFET/load switch turns ON only during a reading and OFF afterwards.
- [ ] Confirm the website/advisor treat readings as fresh for the 30-minute sampling schedule (40-minute timeout).
- [ ] Calibrate the water sensor with real empty/full reservoir readings before displaying percent.
- [ ] Calibrate the TDS/EC sensor with a suitable reference before interpreting ppm or EC; raw ADC is not ppm or mS/cm.
