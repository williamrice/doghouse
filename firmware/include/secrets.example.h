#pragma once

constexpr char WIFI_SSID[] = "YOUR_WIFI_SSID";
constexpr char WIFI_PASSWORD[] = "YOUR_WIFI_PASSWORD";

constexpr char DEVICE_ID[] = "doghouse-01";
constexpr char DEVICE_AUTH_TOKEN[] = "0000000000000000000000000000000000000000000";  // Replace with the registered token.
constexpr char API_URL[] = "http://YOUR_PC_LAN_IP:8080/api/v1/telemetry";

// Optional overrides for this device:
// #define DOGHOUSE_SENSOR_TYPE DHT22
// #define DOGHOUSE_SAMPLE_INTERVAL_MS 60000UL
// #define DOGHOUSE_NTP_SERVER "pool.ntp.org"
