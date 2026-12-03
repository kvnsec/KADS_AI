# KADS AI ESP32 firmware

Open `KADS_AI_ESP32.ino` in Arduino IDE or open this folder as a PlatformIO project.

1. Install `PubSubClient` and `LiquidCrystal_PCF8574`.
2. Copy `secrets.example.h` to `secrets.h` and add your Wi-Fi and Raspberry Pi MQTT settings.
3. Confirm the four pin constants at the top of the sketch match your actual wiring.
4. Select your classic ESP32 board, upload, and open Serial Monitor at 115200 baud.

Full wiring, voltage precautions, calibration and Raspberry Pi broker setup are in `../../../docs/ESP32_WIRING_AND_SETUP.md`.

By default the firmware sends raw ADC for both sensors. It only sends water level as a percentage after you enter real empty/full calibration values. TDS remains raw ADC until a trusted TDS calibration is completed.
