/*
 * KADS AI - ESP32 sensor controller
 * Hardware: 1 x analog TDS/EC module, 1 x analog water-level sensor,
 *           1 x I2C 16x2 LCD (PCF8574 backpack), 1 x push button.
 * Network: Wi-Fi -> Raspberry Pi Mosquitto -> KADS AI Flask/SQLite.
 *
 * IMPORTANT:
 * - This firmware reports the two analog sensors as raw ADC values by default.
 * - It does NOT invent ppm or water-level percentages. Calibrate first.
 * - Copy secrets.example.h to secrets.h and enter your own Wi-Fi/Pi settings.
 * - Verify the pin map below matches the pins you actually wired.
 */

#include <WiFi.h>
#include <Wire.h>
#include <PubSubClient.h>
#include <LiquidCrystal_PCF8574.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "secrets.h"

// ------------------------- PIN MAP -----------------------------------------
// Generic classic ESP32 DevKit assumptions. Change these if your wires differ.
static const uint8_t PIN_I2C_SDA = 21;
static const uint8_t PIN_I2C_SCL = 22;
static const uint8_t PIN_TDS_ADC = 34;       // ADC1 input-only pin
static const uint8_t PIN_WATER_ADC = 35;     // ADC1 input-only pin
static const uint8_t PIN_PAGE_BUTTON = 27;   // Button between GPIO27 and GND
static const uint8_t PIN_WATER_POWER_SWITCH = 26; // Controls external high-side P-MOSFET

// Water sensor calibration. Keep both at -1 until measured with your actual
// reservoir. After calibration, enter raw ADC values for EMPTY and FULL.
// Either direction is supported (full may produce a lower raw ADC count).
static const int WATER_EMPTY_ADC = -1;
static const int WATER_FULL_ADC = -1;

// ------------------------- DEVICE SETTINGS ---------------------------------
static const char *MQTT_TOPIC = "kads/sensors";
static const char *MQTT_CLIENT_ID = "kads-ai-esp32";
// Initial sample at boot, then one sample every 30 minutes.
static const uint32_t SENSOR_SAMPLE_INTERVAL_MS = 30UL * 60UL * 1000UL;
// Switch only the resistive water-level board; keep the TDS conditioner powered.
static const uint32_t WATER_SENSOR_SETTLE_MS = 100;
static const uint32_t TDS_SAMPLE_SPACING_MS = 40;
static const uint32_t WATER_SAMPLE_SPACING_MS = 5;
static const uint32_t PUBLISH_RETRY_INTERVAL_MS = 5000;
static const uint32_t NETWORK_RETRY_INTERVAL_MS = 5000;
static const uint32_t BUTTON_DEBOUNCE_MS = 45;
static const uint8_t ADC_SAMPLE_COUNT = 30;
static const uint8_t LCD_COLUMNS = 16;
static const uint8_t LCD_ROWS = 2;
static const uint8_t LCD_PAGE_COUNT = 7;

WiFiClient wifiClient;
PubSubClient mqttClient(wifiClient);
LiquidCrystal_PCF8574 *lcd = nullptr;

uint16_t tdsRaw = 0;
uint16_t waterRaw = 0;
float waterPercent = NAN;
uint8_t currentPage = 0;
uint32_t lastSensorSample = 0;
uint32_t lastPublishAttempt = 0;
bool readingPending = false;
uint32_t lastNetworkAttempt = 0;
uint32_t lastLcdRefresh = 0;
uint32_t lastDebounceTime = 0;
bool lastButtonReading = HIGH;
bool stableButtonState = HIGH;

// ------------------------- LCD HELPERS -------------------------------------
uint8_t findLcdAddress() {
  // Supports common PCF8574 (0x20-0x27) and PCF8574A (0x38-0x3F) backpacks.
  const uint8_t ranges[][2] = {{0x20, 0x27}, {0x38, 0x3F}};
  for (uint8_t range = 0; range < 2; ++range) {
    for (uint8_t address = ranges[range][0]; address <= ranges[range][1]; ++address) {
      Wire.beginTransmission(address);
      if (Wire.endTransmission() == 0) return address;
    }
  }
  return 0;
}

void lcdLine(uint8_t row, const char *value) {
  if (!lcd) return;
  lcd->setCursor(0, row);
  const size_t length = value ? strlen(value) : 0;
  for (uint8_t i = 0; i < LCD_COLUMNS; ++i) {
    const char ch = (i < length) ? value[i] : ' ';
    lcd->print(ch);
  }
}

void initLcd() {
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  const uint8_t address = findLcdAddress();
  if (address == 0) {
    Serial.println("LCD not found. Check I2C wiring/address.");
    return;
  }
  Serial.printf("I2C LCD found at 0x%02X\n", address);
  lcd = new LiquidCrystal_PCF8574(address);
  lcd->begin(LCD_COLUMNS, LCD_ROWS, Wire);
  lcd->setBacklight(255);
  lcd->clear();
  lcdLine(0, "KADS AI READY");
  lcdLine(1, "Starting sensors");
}

void renderLcd() {
  if (!lcd) return;
  char line1[24] = {0};
  char line2[24] = {0};

  switch (currentPage) {
    case 0:
      snprintf(line1, sizeof(line1), "KADS AI");
      snprintf(line2, sizeof(line2), "KADS HYDROPONICS");
      break;
    case 1:
      snprintf(line1, sizeof(line1), "TDS / EC RAW");
      snprintf(line2, sizeof(line2), "ADC: %u", tdsRaw);
      break;
    case 2:
      snprintf(line1, sizeof(line1), "RESERVOIR LEVEL");
      if (isfinite(waterPercent)) {
        snprintf(line2, sizeof(line2), "Level: %.1f%%", waterPercent);
      } else {
        snprintf(line2, sizeof(line2), "ADC: %u (raw)", waterRaw);
      }
      break;
    case 3:
      snprintf(line1, sizeof(line1), "WI-FI STATUS");
      if (WiFi.status() == WL_CONNECTED) {
        snprintf(line2, sizeof(line2), "Connected %ddBm", WiFi.RSSI());
      } else {
        snprintf(line2, sizeof(line2), "Disconnected");
      }
      break;
    case 4:
      snprintf(line1, sizeof(line1), "MQTT STATUS");
      snprintf(line2, sizeof(line2), "%s", mqttClient.connected() ? "Connected" : "Disconnected");
      break;
    case 5:
      snprintf(line1, sizeof(line1), "RASPBERRY PI");
      if (WiFi.status() == WL_CONNECTED) {
        snprintf(line2, sizeof(line2), "%s", WiFi.localIP().toString().c_str());
      } else {
        snprintf(line2, sizeof(line2), "No Wi-Fi address");
      }
      break;
    case 6:
    default:
      snprintf(line1, sizeof(line1), "KADS AI");
      snprintf(line2, sizeof(line2), "HYDROPONICS");
      break;
  }

  lcdLine(0, line1);
  lcdLine(1, line2);
}

// ------------------------- SENSOR HELPERS ----------------------------------
void setWaterSensorPower(bool enabled) {
  // High-side P-channel MOSFET: GPIO LOW = sensor power ON, HIGH = OFF.
  digitalWrite(PIN_WATER_POWER_SWITCH, enabled ? LOW : HIGH);
}

uint16_t readAveragedADC(uint8_t pin, uint32_t spacingMs) {
  uint32_t total = 0;
  for (uint8_t i = 0; i < ADC_SAMPLE_COUNT; ++i) {
    total += analogRead(pin);
    delay(spacingMs);
  }
  return static_cast<uint16_t>(total / ADC_SAMPLE_COUNT);
}

float calculateWaterPercent(uint16_t raw) {
  if (WATER_EMPTY_ADC < 0 || WATER_FULL_ADC < 0 || WATER_EMPTY_ADC == WATER_FULL_ADC) {
    return NAN;
  }
  const float percentage =
      (static_cast<float>(raw) - WATER_EMPTY_ADC) * 100.0f /
      (static_cast<float>(WATER_FULL_ADC) - WATER_EMPTY_ADC);
  if (percentage < 0.0f) return 0.0f;
  if (percentage > 100.0f) return 100.0f;
  return percentage;
}

void sampleSensors() {
  // Gravity/SEN0244-style TDS conditioners use AC excitation at the probe.
  // Keep this module on regulated 3.3 V; do not use an ESP32 GPIO as its supply.
  tdsRaw = readAveragedADC(PIN_TDS_ADC, TDS_SAMPLE_SPACING_MS);

  // The exposed-trace water-level sensor is resistive. Energise only while sampling.
  setWaterSensorPower(true);
  delay(WATER_SENSOR_SETTLE_MS);
  waterRaw = readAveragedADC(PIN_WATER_ADC, WATER_SAMPLE_SPACING_MS);
  setWaterSensorPower(false);

  waterPercent = calculateWaterPercent(waterRaw);
  readingPending = true;

  Serial.printf("TDS ADC=%u | Water ADC=%u", tdsRaw, waterRaw);
  if (isfinite(waterPercent)) Serial.printf(" | Water=%.1f%%", waterPercent);
  Serial.println(" | water sensor power OFF");
}

// ------------------------- NETWORK HELPERS ---------------------------------
void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.printf("Connecting to Wi-Fi: %s\n", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
}

bool connectMqtt() {
  if (WiFi.status() != WL_CONNECTED || mqttClient.connected()) return mqttClient.connected();

  Serial.printf("Connecting to MQTT broker %s:%u ...\n", MQTT_HOST, MQTT_PORT);
  bool connected = false;
  if (strlen(MQTT_USERNAME) > 0) {
    connected = mqttClient.connect(MQTT_CLIENT_ID, MQTT_USERNAME, MQTT_PASSWORD);
  } else {
    connected = mqttClient.connect(MQTT_CLIENT_ID);
  }

  if (connected) {
    Serial.println("MQTT connected.");
  } else {
    Serial.printf("MQTT connection failed, state=%d\n", mqttClient.state());
  }
  return connected;
}

bool publishSensorData() {
  if (!mqttClient.connected()) return false;

  char payload[256];
  char waterUnit[12];
  float waterValue;
  if (isfinite(waterPercent)) {
    waterValue = waterPercent;
    snprintf(waterUnit, sizeof(waterUnit), "percent");
  } else {
    waterValue = static_cast<float>(waterRaw);
    snprintf(waterUnit, sizeof(waterUnit), "adc");
  }

  // This payload matches mqtt_client.py and the KADS AI SQLite schema.
  // TDS stays raw ADC until calibrated with a trusted reference solution/meter.
  const int length = snprintf(
      payload, sizeof(payload),
      "{\"device\":\"KADS_AI_ESP32\",\"tds\":%u,\"tds_unit\":\"adc\","
      "\"water_level\":%.2f,\"water_level_unit\":\"%s\"}",
      static_cast<unsigned int>(tdsRaw), waterValue, waterUnit);

  if (length > 0 && length < static_cast<int>(sizeof(payload))) {
    const bool ok = mqttClient.publish(MQTT_TOPIC, payload, false);
    Serial.printf("MQTT publish %s: %s\n", ok ? "OK" : "FAILED", payload);
    return ok;
  }
  Serial.println("MQTT payload formatting error; message not sent.");
  return false;
}

// ------------------------- BUTTON / SETUP ----------------------------------
void updateButton() {
  const bool reading = digitalRead(PIN_PAGE_BUTTON);
  if (reading != lastButtonReading) {
    lastDebounceTime = millis();
    lastButtonReading = reading;
  }

  if ((millis() - lastDebounceTime) > BUTTON_DEBOUNCE_MS && reading != stableButtonState) {
    stableButtonState = reading;
    if (stableButtonState == LOW) {
      currentPage = (currentPage + 1) % LCD_PAGE_COUNT;
      renderLcd();
    }
  }
}

void setup() {
  Serial.begin(115200);
  delay(250);
  Serial.println("\nKADS AI ESP32 starting...");

  pinMode(PIN_PAGE_BUTTON, INPUT_PULLUP);
  // Keep the external active-low P-MOSFET OFF throughout reset/startup.
  // A 100k gate-to-source pull-up is also required in the physical circuit.
  digitalWrite(PIN_WATER_POWER_SWITCH, HIGH);
  pinMode(PIN_WATER_POWER_SWITCH, OUTPUT);
  setWaterSensorPower(false);

  analogReadResolution(12);
  analogSetPinAttenuation(PIN_TDS_ADC, ADC_11db);
  analogSetPinAttenuation(PIN_WATER_ADC, ADC_11db);

  initLcd();
  sampleSensors();
  renderLcd();

  mqttClient.setServer(MQTT_HOST, MQTT_PORT);
  mqttClient.setKeepAlive(30);
  mqttClient.setSocketTimeout(5);
  mqttClient.setBufferSize(256);

  // The startup sample above remains pending until MQTT is connected.
  lastSensorSample = millis();
  connectWiFi();
  lastPublishAttempt = 0;
  lastNetworkAttempt = millis();
}

void loop() {
  const uint32_t now = millis();
  updateButton();

  if (WiFi.status() != WL_CONNECTED && now - lastNetworkAttempt >= NETWORK_RETRY_INTERVAL_MS) {
    lastNetworkAttempt = now;
    connectWiFi();
  }

  if (WiFi.status() == WL_CONNECTED && !mqttClient.connected() &&
      now - lastNetworkAttempt >= NETWORK_RETRY_INTERVAL_MS) {
    lastNetworkAttempt = now;
    connectMqtt();
  }

  mqttClient.loop();

  if (now - lastSensorSample >= SENSOR_SAMPLE_INTERVAL_MS) {
    sampleSensors();
    lastSensorSample = millis();
  }

  // Publish once per sample. Retry the pending reading every five seconds if
  // MQTT is temporarily unavailable; do not repeatedly power/read the sensors.
  if (readingPending && mqttClient.connected() &&
      now - lastPublishAttempt >= PUBLISH_RETRY_INTERVAL_MS) {
    lastPublishAttempt = now;
    if (publishSensorData()) readingPending = false;
  }

  if (now - lastLcdRefresh >= 500) {
    lastLcdRefresh = now;
    renderLcd();
  }

  delay(5);
}
