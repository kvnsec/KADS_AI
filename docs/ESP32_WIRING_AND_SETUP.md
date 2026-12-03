# ESP32 firmware, wiring and Raspberry Pi connection

This firmware is for the current sensor-only build:

- One analog TDS/EC sensor module
- One analog water-level sensor
- One 16x2 I2C LCD with a PCF8574 backpack
- One momentary push button
- One ESP32 sending readings to the Raspberry Pi over Wi-Fi and MQTT

## 1. Pin map used by the supplied sketch

Only the LCD pins (SDA 21, SCL 22) are confirmed from earlier wiring notes. The others are standard choices for a classic ESP32. **Check your wires against this table before uploading**, and change the `PIN_...` values in `KADS_AI_ESP32.ino` if needed.

| Device connection | ESP32 pin | Notes |
|---|---:|---|
| LCD SDA | GPIO 21 | I2C data |
| LCD SCL | GPIO 22 | I2C clock |
| TDS module AO / OUT | GPIO 34 | ADC1 input-only pin |
| Water-level sensor S / AO | GPIO 35 | ADC1 input-only pin |
| Push button signal | GPIO 27 | Other button leg to GND; uses internal pull-up |
| Water sensor power control | GPIO 26 | Controls an external active-low P-channel MOSFET / 3.3 V load switch; not a direct sensor supply |
| TDS module VCC | 3V3 | Keep on regulated 3.3 V if the exact module supports it; confirm its label/datasheet |
| Water sensor VCC | Switched 3V3 | From MOSFET/load-switch output, not the GPIO pin |
| All grounds | GND | ESP32 and sensor grounds must be common |

GPIO 34 and 35 are selected because they are ADC1 pins, which remain available while Wi-Fi is active on a classic ESP32. GPIO 34/35 are input-only, which is suitable for analog sensors.

### Sensor power cycling (important)

The firmware takes an initial reading at startup, then samples every **30 minutes**. It powers the resistive water-level sensor only for the measurement window (100 ms settling plus ADC sampling), then switches it off. This reduces the time DC current passes through its exposed conductive traces and helps slow electrolytic corrosion. The TDS/EC conditioner is left powered from regulated 3.3 V. If your module is the common Gravity/SEN0244-style TDS V1.0, its probe uses AC excitation to reduce electrode polarization. Confirm the exact board marking before relying on that assumption.

**Water-level sensor power switch wiring (high-side P-channel MOSFET):**

- 3.3 V rail → MOSFET source.
- MOSFET drain → water-level sensor `+` / VCC.
- Water-level sensor `-` / GND → common GND.
- Water-level sensor `S` / signal → GPIO 35 (ADC1).
- MOSFET gate → GPIO 26 through a small series resistor (about 220 Ω).
- 100 kΩ resistor from MOSFET gate to its source / 3.3 V keeps it OFF while the ESP32 is resetting.
- Use a logic-level P-channel MOSFET specified to switch fully at VGS = -2.5 V or better, or a 3.3 V load-switch module whose enable input is 3.3 V compatible.
- In this build GPIO 26 LOW turns the water sensor ON; GPIO 26 HIGH turns it OFF.
- Keep grounds common. The TDS module VCC stays on the regulated 3.3 V rail and its analog output goes to GPIO 34.

Do not connect sensor VCC directly to GPIO 26. The GPIO only controls the MOSFET/load switch. If your water-level sensor/module requires 5 V, do not use this 3.3 V switch wiring; use a correctly rated 5 V load switch and ensure the signal reaching GPIO 35 is within the ESP32 ADC input range.

### Important electrical checks

- ESP32 GPIOs are **not 5 V tolerant**. Never connect a 5 V analog output to GPIO 34 or GPIO 35. Power each sensor module from 3.3 V only if its own board is specified to support 3.3 V, and check that its signal output remains within the ESP32 ADC input range.
- On a classic ESP32, the 11 dB ADC attenuation range is approximately 0.15–3.1 V. A signal above that range may saturate the reading; do not treat the maximum ADC count as a calibrated physical measurement.
- The common 1602 PCF8574 LCD backpack is often powered at 5 V and may pull SDA/SCL up to 5 V. If the LCD backpack is powered at 5 V, put a **bidirectional I2C logic-level shifter** between the LCD and ESP32 unless you have confirmed that the I2C pull-ups are to 3.3 V. Connect the shifter LV side to 3.3 V / ESP32, HV side to 5 V / LCD, and share GND. Do not assume the backpack's I2C lines are safe just because the ESP32 can communicate with them.
- The ESP32, sensor modules, LCD power supply and Raspberry Pi do not need to share a power rail, but all low-voltage signal grounds on the ESP32 side must be common.
- Keep the electronics away from splashes and condensation. Disconnect power before changing wiring.

## 2. Sensor calibration status

The supplied sketch samples every 30 minutes, takes an initial reading at startup, and sends TDS as `adc` (raw ADC count). It doesn't report ppm or EC because the TDS module must be calibrated against a known reference before that conversion is trustworthy.

The water-level sensor is also sent as raw `adc` by default. To enable percentage output:

1. Install the sensor in its final position in the actual reservoir.
2. Record the raw `Water ADC` value with the reservoir at the chosen empty reference level.
3. Record the raw `Water ADC` value at the chosen full reference level.
4. Enter those two readings in `WATER_EMPTY_ADC` and `WATER_FULL_ADC` near the top of the sketch.
5. Upload and verify the result over the full operating range.

The code supports either increasing or decreasing ADC readings as the water level rises. Leave both calibration constants at `-1` until the two real reference values are known. Do not use the earlier sample values as empty/full calibration points unless they were measured at those exact levels.

## 3. Install and configure the ESP32 sketch

### Arduino IDE

Install these libraries from Library Manager:

- **PubSubClient** by Nick O'Leary
- **LiquidCrystal_PCF8574** by Matthias Hertel (PCF8574-based I2C LCD library)

Open `hardware/esp32/KADS_AI_ESP32/KADS_AI_ESP32.ino`.

Copy `secrets.example.h` in the same folder and name the copy `secrets.h`. Edit the copy with:

- Your Wi-Fi network name and password.
- The Raspberry Pi's LAN IP address, without `http://` and without `:5000`.
- MQTT username and password if the Mosquitto broker requires authentication.

Find the Pi address on the Pi with:

```bash
hostname -I
```

The ESP32 and Pi must be on the same reachable local network. If the school Wi-Fi uses client isolation, the ESP32 may not be allowed to connect directly to the Pi; use a permitted network that allows device-to-device communication.

Select the board matching your ESP32 module (for a classic ESP32 DevKit, usually **ESP32 Dev Module**) and upload at 115200 baud. Open Serial Monitor to see Wi-Fi/MQTT state and raw readings.

### PlatformIO option

The folder includes `platformio.ini`. Copy `secrets.example.h` to `secrets.h`, edit it, then open the firmware folder as a PlatformIO project and build/upload `esp32dev`.

## 4. Raspberry Pi Mosquitto setup

The Flask application subscribes locally to `localhost:1883`, on topic `kads/sensors`. The ESP32 connects to the Pi's LAN address on the same port.

Install Mosquitto if it is not already installed:

```bash
sudo apt update
sudo apt install -y mosquitto mosquitto-clients
```

For a LAN-connected ESP32, configure a broker listener and authentication. First create an MQTT account:

```bash
sudo mosquitto_passwd -c /etc/mosquitto/passwd kads-esp32
```

Create `/etc/mosquitto/conf.d/kads-ai.conf` (check existing Mosquitto config first so you do not define duplicate listeners):

```conf
listener 1883 0.0.0.0
allow_anonymous false
password_file /etc/mosquitto/passwd
```

Then restart and check the broker:

```bash
sudo systemctl restart mosquitto
sudo systemctl status mosquitto --no-pager
```

Because sensor readings are scheduled every 30 minutes, make sure the Pi's private `.env` contains `KADS_ESP32_TIMEOUT_SECONDS=2400` and `KADS_AI_STALE_SECONDS=2400`. If you already created `.env` during an earlier setup, edit those two existing values; copying `.env.example` does not update an existing `.env` file.

Use the same MQTT username/password in the ESP32 `secrets.h` and in the Pi's private `.env` file:

```dotenv
KADS_MQTT_USERNAME=kads-esp32
KADS_MQTT_PASSWORD=YOUR_MQTT_PASSWORD
```

Use a password without shell-special characters if you plan to source `.env` using the included run script. Keep `.env` and `secrets.h` out of GitHub. Do not expose port 1883 to the public internet.

## 5. End-to-end test

On the Pi, with KADS AI and Mosquitto running, open a terminal and subscribe:

```bash
mosquitto_sub -h localhost -t kads/sensors -v -u kads-esp32 -P 'YOUR_MQTT_PASSWORD'
```

Reset the ESP32. Once Wi-Fi and MQTT connect, the terminal should show the startup reading, then one new reading every 30 minutes, similar in shape to:

```json
{"device":"KADS_AI_ESP32","tds":1650,"tds_unit":"adc","water_level":1976.00,"water_level_unit":"adc"}
```

The numbers above are examples only. Your sensor readings will be different.

Then open the dashboard and check:

- ESP32 status becomes connected after a fresh MQTT message.
- TDS and water-level values update.
- History gains a new row with source `mqtt`.
- The AI Advisor warns that the sensor units are uncalibrated until calibration is completed.

The browser dashboard uses the Pi Flask API; it does not connect directly to the ESP32. Because the sensor cycle is 30 minutes, the Pi and advisor allow up to 40 minutes before declaring controller data stale (2400 seconds by default).
