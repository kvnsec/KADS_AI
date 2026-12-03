# KADS AI – Smart Hydroponics Monitoring System

I'm an 11th-grade student, and KADS AI is my project for monitoring a hydroponics reservoir with an ESP32 and a Raspberry Pi. I learned the basics of sensors, ESP32 boards and MQTT from Google searches and YouTube tutorials, then planned and built my own version.

## What it does

- Reads a TDS/EC sensor and a water-level sensor
- Shows readings on a 16x2 LCD, with one button to change pages
- Sends readings to a Raspberry Pi over Wi-Fi using MQTT
- Saves them in an SQLite database
- Shows live readings, history and alerts on a Flask dashboard
- Flags problems such as old data or a low water level

The "advisor" follows rules written in Python. It isn't a trained AI model.

## Photos

![Hydroponics setup inside the grow tent](images/grow-setup.png)
*My hydroponics setup. The wiring may differ from the current version of the code.*

![ESP32 on a breadboard with the LCD showing system uptime](images/esp32-lcd.png)
*ESP32 and LCD during an earlier stage of the build.*

## Dashboard

These screenshots use simulated test data, not live sensor readings.

![Sensor readings and history on the dashboard](images/dashboard-readings.png)

![Rules-based advisor on the dashboard](images/dashboard-advisor.png)

## How the system is connected

```text
TDS/EC sensor ─┐
               ├── ESP32 ── Wi-Fi / MQTT ── Raspberry Pi
Water sensor ──┘                              │
LCD + button                                  ├── SQLite database
                                              │
                                              └── Flask dashboard + local advisor
```

## Hardware

- ESP32 development board
- Analog TDS/EC sensor module
- Analog water-level sensor
- 16x2 I2C LCD (PCF8574 backpack)
- Push button
- MOSFET or load switch to power the water-level sensor
- Raspberry Pi

The firmware currently uses these default pin assumptions:

| Part | ESP32 pin |
|---|---:|
| LCD SDA | GPIO 21 |
| LCD SCL | GPIO 22 |
| TDS/EC analog output | GPIO 34 |
| Water-level analog output | GPIO 35 |
| LCD page button | GPIO 27 |
| Water-sensor power switch control | GPIO 26 |

GPIO 26 only controls the switch. It doesn't power the sensor directly.

## Software

Arduino C++ on the ESP32; Python, Flask, MQTT and SQLite on the Pi; HTML, CSS and JavaScript for the dashboard.

## Readings and sampling

The ESP32 takes a reading at startup and then every 30 minutes. The water-level sensor is only powered while it's being read, which helps slow corrosion.

Both sensors send raw ADC numbers until calibrated. These are not ppm or percentages.

## Project folders

```text
├── app.py              # Flask website and API
├── advisor.py          # Warning rules
├── database.py         # SQLite functions
├── mqtt_client.py      # Receives readings on the Pi
├── templates/          # Dashboard HTML
├── static/             # CSS and JavaScript
├── hardware/esp32/     # ESP32 code
├── docs/               # Wiring and setup guides
└── tests/              # Automated tests
```

## Setup

1. Install Python 3 and the Mosquitto MQTT broker on the Raspberry Pi.
2. Copy `.env.example` to `.env` and edit it.
3. In `hardware/esp32/KADS_AI_ESP32/`, copy `secrets.example.h` to `secrets.h` and add your Wi-Fi and Pi details.
4. Check the [wiring guide](docs/ESP32_WIRING_AND_SETUP.md), then upload the code to the ESP32.
5. Run `./run.sh` on the Pi. It installs the Python packages and starts the dashboard.
6. Open `http://<RASPBERRY_PI_IP>:5000` on the same network.

More details: [MQTT message format](docs/ESP32_MQTT_CONTRACT.md), [deployment checklist](docs/DEPLOYMENT_CHECKLIST.md) and [testing without the ESP32](docs/SIMULATED_PIPELINE_TEST.md).

## Current status

The software has automated tests. I still need to check the pin map against my wiring, calibrate both sensors and test the whole system on the real hardware.

## Safety

- Never upload `.env` or `secrets.h`; they hold passwords.
- ESP32 pins can't handle 5 V. Check sensor and LCD voltages before connecting them.
- The dashboard has no login, so keep it on a trusted network.

## What I learned

This project didn't work smoothly the first time. I had problems with MQTT and the Raspberry Pi server, and the main one was that sensor readings weren't reaching the dashboard. I didn't have a confirmed crash message to go on, so I used AI to help me understand what could be wrong.

The cause was the broker address. The ESP32 has to connect to the Pi using the Pi's local network IP address. `localhost` means "this same device", so on the ESP32 it points back to the ESP32. I set the ESP32 to use the Pi's IP address, while the program on the Pi still connects to `localhost:1883`.

It taught me how electronics, code, databases and networking fit together.
