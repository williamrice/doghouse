#include <Arduino.h>
#include <TFT_eSPI.h>
#ifdef DOGHOUSE_DISPLAY_DEMO
#include "demo_response.h"
#else
#include <WiFi.h>
#endif

#include "display_api.h"
#include "display_config.h"

namespace {
constexpr uint16_t background = 0x08A4;
constexpr uint16_t muted = 0x9D38;
constexpr uint16_t green = 0x4F10;
constexpr time_t earliestValidClock = 1704067200;  // 2024-01-01 UTC
TFT_eSPI tft;
Reading reading{};
bool hasReading = false;
bool backendOk = false;
bool currentReadingAvailable = false;
#ifndef DOGHOUSE_DISPLAY_DEMO
constexpr unsigned long wifiRetryMs = 15000;
bool wifiWasUp = false;
bool pollImmediately = true;
unsigned long lastPoll = 0;
unsigned long lastWifiAttempt = 0;
#endif

void pollReading()
{
  const auto result = fetchReading(reading);
  backendOk = result != FetchResult::Failed;
  currentReadingAvailable = result == FetchResult::ReadingAvailable;
  hasReading = hasReading || currentReadingAvailable;
  if (backendOk) {
    Serial.println(currentReadingAvailable ? "Sensor reading received" : "No sensor reading available");
  }
}

void updateRegion(char *previous, const char *value, int top, int height, int font, uint16_t color, uint8_t scale = 1)
{
  if (strcmp(previous, value) == 0) {
    return;
  }
  strcpy(previous, value);
  tft.fillRect(0, top, 320, height, background);
  tft.setTextColor(color, background);
  tft.setTextSize(scale);
  tft.drawString(value, 160, top + height / 2, font);
}

void render(bool wifiUp, time_t now)
{
  static char previousTemperature[24]{};
  static char previousHumidity[24]{};
  static char previousStatus[40]{};
  static char previousConnection[40]{};
  char temperature[24] = "-- F";
  char humidity[24] = "Humidity  -- %";
  char status[40] = "Waiting for a reading";
  if (hasReading) {
    snprintf(temperature, sizeof(temperature), "%.1f F", reading.temperatureF);
    snprintf(humidity, sizeof(humidity), "Humidity  %.0f %%", reading.humidityPercent);
  }
  const bool clockReady = now >= earliestValidClock;
  const bool timeKnown = hasReading && clockReady && reading.measuredAt > 0 && reading.measuredAt <= now;
  const bool fresh = wifiUp && backendOk && currentReadingAvailable && timeKnown &&
                     now - reading.measuredAt < DISPLAY_STALE_SECONDS;
  if (hasReading) {
    if (timeKnown) {
      snprintf(status, sizeof(status), "%s  |  %lld min ago", fresh ? "LIVE" : "STALE",
               static_cast<long long>((now - reading.measuredAt) / 60));
    } else {
      snprintf(status, sizeof(status), "STALE  |  Reading time unknown");
    }
  } else if (backendOk) {
    snprintf(status, sizeof(status), "No sensor reading");
  }

#ifdef DOGHOUSE_DISPLAY_DEMO
  const char *connection = backendOk ? "DEMO  |  Mock telemetry" : "DEMO  |  Invalid mock response";
#else
  const char *connection = !wifiUp ? "Wi-Fi offline" :
                           !clockReady ? "Wi-Fi connected  |  Syncing clock" :
                           backendOk ? "Wi-Fi connected  |  API online" :
                                       "Wi-Fi connected  |  API offline";
#endif
  updateRegion(previousTemperature, temperature, 72, 58, 4, TFT_WHITE, 2);
  updateRegion(previousHumidity, humidity, 136, 32, 4, TFT_WHITE);
  updateRegion(previousStatus, status, 176, 24, 2, fresh ? green : hasReading ? TFT_ORANGE : muted);
  updateRegion(previousConnection, connection, 208, 24, 2, muted);
}
}

void setup()
{
  Serial.begin(115200);
  tft.init();
  tft.setRotation(1);
  pinMode(21, OUTPUT);
  digitalWrite(21, HIGH);
  tft.fillScreen(background);
  tft.setTextDatum(MC_DATUM);
  tft.setTextColor(TFT_WHITE, background);
  tft.drawString("Doghouse Monitor", 160, 23, 4);
  tft.setTextColor(muted, background);
  tft.drawString("DOGHOUSE TEMPERATURE", 160, 57, 2);

#ifdef DOGHOUSE_DISPLAY_DEMO
  Serial.println("Demo mode: using mock JSON");
  pollReading();
  render(true, demoNow);
#else
  if (!displayConfigured()) {
    tft.drawString("Configure include/secrets.h", 160, 120, 2);
    Serial.println("Wi-Fi SSID, display token and TLS root CA are required");
    return;
  }
  render(false, time(nullptr));
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  lastWifiAttempt = millis();
  configTime(0, 0, "pool.ntp.org");
#endif
}

void loop()
{
#ifdef DOGHOUSE_DISPLAY_DEMO
  delay(1000);
#else
  if (!displayConfigured()) {
    delay(1000);
    return;
  }
  const unsigned long now = millis();
  const bool wifiUp = WiFi.status() == WL_CONNECTED;
  const time_t wallClock = time(nullptr);
  const bool clockReady = wallClock >= earliestValidClock;
  if (wifiUp != wifiWasUp) {
    Serial.println(wifiUp ? "Wi-Fi connected" : "Wi-Fi disconnected");
    wifiWasUp = wifiUp;
    pollImmediately = true;
    backendOk = false;
  }
  if (!wifiUp && now - lastWifiAttempt >= wifiRetryMs) {
    lastWifiAttempt = now;
    WiFi.reconnect();
  }
  render(wifiUp, wallClock);
  if (wifiUp && clockReady && (pollImmediately || now - lastPoll >= DISPLAY_POLL_MS)) {
    pollReading();
    pollImmediately = false;
    lastPoll = millis();
  }
  delay(50);
#endif
}
