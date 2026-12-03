#pragma once

// Copy this file to secrets.h and fill in your own network settings.
// Do not commit secrets.h to GitHub.

#define WIFI_SSID       "YOUR_WIFI_NAME"
#define WIFI_PASSWORD   "YOUR_WIFI_PASSWORD"

// Raspberry Pi LAN IP address only (no http:// and no :5000 port).
// Find it on the Pi with: hostname -I
#define MQTT_HOST       "192.168.1.XXX"
#define MQTT_PORT       1883

// Leave both empty only if your Mosquitto broker intentionally allows
// anonymous access on your trusted local network.
#define MQTT_USERNAME   ""
#define MQTT_PASSWORD   ""
