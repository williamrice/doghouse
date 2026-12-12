#include "display_api.h"
#include "display_config.h"

#include <Arduino.h>
#include <ArduinoJson.h>
#include <cmath>

#ifdef DOGHOUSE_DISPLAY_DEMO
#include "demo_response.h"
#else
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#endif

namespace {
constexpr size_t maxBodyBytes = 512;

FetchResult parseReading(const char *body, size_t length, Reading &reading)
{
  JsonDocument doc;
  const auto error = deserializeJson(doc, body, length, DeserializationOption::NestingLimit(1));
  const char *device = doc["device_id"];
  if (error || !device || strcmp(device, DISPLAY_DEVICE_ID) != 0 ||
      doc["temperature_f"].isUnbound() || doc["humidity_percent"].isUnbound() ||
      doc["measured_at_unix"].isUnbound()) {
    Serial.println("Invalid display response");
    return FetchResult::Failed;
  }
  const auto temperature = doc["temperature_f"];
  const auto humidity = doc["humidity_percent"];
  const auto measuredAt = doc["measured_at_unix"];
  if (temperature.isNull() && humidity.isNull() && measuredAt.isNull()) {
    return FetchResult::NoReading;
  }
  const Reading candidate{temperature.as<float>(), humidity.as<float>(), measuredAt.as<time_t>()};
  if (!temperature.is<float>() || !humidity.is<float>() ||
      (!measuredAt.isNull() && (!measuredAt.is<time_t>() || candidate.measuredAt <= 0)) ||
      !std::isfinite(candidate.temperatureF) || candidate.temperatureF < -40 || candidate.temperatureF > 257 ||
      !std::isfinite(candidate.humidityPercent) || candidate.humidityPercent < 0 || candidate.humidityPercent > 100) {
    Serial.println("Invalid reading values");
    return FetchResult::Failed;
  }
  reading = candidate;
  return FetchResult::ReadingAvailable;
}
}

bool displayConfigured()
{
  return WIFI_SSID[0] && DISPLAY_READ_TOKEN[0] && DISPLAY_ROOT_CA[0];
}

FetchResult fetchReading(Reading &reading)
{
#ifdef DOGHOUSE_DISPLAY_DEMO
  static_assert(sizeof(demoResponse) - 1 <= maxBodyBytes, "Demo JSON exceeds the response size limit");
  return parseReading(demoResponse, sizeof(demoResponse) - 1, reading);
#else
  constexpr uint16_t requestTimeoutMs = 5000;
  WiFiClientSecure client;
  client.setCACert(DISPLAY_ROOT_CA);
  client.setHandshakeTimeout(5);

  HTTPClient http;
  http.setConnectTimeout(requestTimeoutMs);
  http.setTimeout(requestTimeoutMs);
  http.useHTTP10(true);
  http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);

  String url = DISPLAY_API_BASE_URL;
  if (!url.startsWith("https://") || !http.begin(client, url + "/api/v1/display/" + DISPLAY_DEVICE_ID)) {
    Serial.println("Invalid HTTPS API URL");
    return FetchResult::Failed;
  }
  http.addHeader("Authorization", String("Bearer ") + DISPLAY_READ_TOKEN);
  const int status = http.GET();
  if (status != HTTP_CODE_OK) {
    Serial.printf("Display request failed (%d)\n", status);
    return FetchResult::Failed;
  }
  const int size = http.getSize();
  if (size <= 0 || size > static_cast<int>(maxBodyBytes)) {
    Serial.println("Missing or invalid response Content-Length");
    return FetchResult::Failed;
  }

  char body[maxBodyBytes];
  auto &stream = http.getStream();
  const unsigned long started = millis();
  int received = 0;
  while (received < size && millis() - started < requestTimeoutMs) {
    const int count = stream.read(reinterpret_cast<uint8_t *>(body + received), size - received);
    if (count > 0) {
      received += count;
    } else if (!stream.connected()) {
      break;
    } else {
      delay(1);
    }
  }
  http.end();
  if (received != size) {
    Serial.println("Incomplete display response");
    return FetchResult::Failed;
  }

  return parseReading(body, received, reading);
#endif
}
