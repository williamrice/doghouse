#include <Arduino.h>
#include <DHT.h>
#include <ESP8266HTTPClient.h>
#include <ESP8266WiFi.h>
#include <WiFiClient.h>
#include <coredecls.h>
#include <time.h>

#ifdef DOGHOUSE_BUILD_WITH_PLACEHOLDERS
#include "secrets.example.h"
#else
#include "secrets.h"
#endif

#ifndef DOGHOUSE_SENSOR_TYPE
#define DOGHOUSE_SENSOR_TYPE DHT11
#endif

#ifndef DOGHOUSE_SAMPLE_INTERVAL_MS
#define DOGHOUSE_SAMPLE_INTERVAL_MS 60000UL
#endif

#ifndef DOGHOUSE_NTP_SERVER
#define DOGHOUSE_NTP_SERVER "pool.ntp.org"
#endif

namespace
{
constexpr uint8_t SENSOR_PIN = D2;
constexpr uint8_t SENSOR_TYPE = DOGHOUSE_SENSOR_TYPE;
constexpr char FIRMWARE_VERSION[] = "0.2.0";
constexpr const char *SENSOR_MODEL = SENSOR_TYPE == DHT11 ? "DHT11" : "DHT22";
constexpr uint32_t SAMPLE_INTERVAL_MS = DOGHOUSE_SAMPLE_INTERVAL_MS;
constexpr uint32_t WIFI_ATTEMPT_MS = 15000;
constexpr uint32_t INITIAL_RETRY_MS = 2000;
constexpr uint32_t MAX_RETRY_MS = 60000;
constexpr uint32_t SEND_SPACING_MS = 1000;
constexpr uint16_t HTTP_TIMEOUT_MS = 5000;
constexpr uint8_t QUEUE_CAPACITY = 16;
constexpr char ACCEPTANCE_BODY[] = "{\"accepted\":true}";

static_assert(SENSOR_TYPE == DHT11 || SENSOR_TYPE == DHT22, "Select DHT11 or DHT22");
static_assert(SAMPLE_INTERVAL_MS >= 2000, "DHT sensors require at least two seconds between samples");
static_assert(sizeof(DEVICE_ID) > 1 && sizeof(DEVICE_ID) <= 65, "Device ID must be 1–64 characters");

struct Reading
{
  char id[34];
  char payload[384];
  size_t length;
};

enum class WifiState
{
  Idle,
  Connecting,
  Connected
};

DHT sensor(SENSOR_PIN, SENSOR_TYPE);
Reading queue[QUEUE_CAPACITY];
uint8_t queueHead = 0;
uint8_t queueSize = 0;
uint32_t dropped = 0;
uint32_t bootNonce[3];
uint32_t sequence = 0;

WifiState wifiState = WifiState::Idle;
uint32_t wifiChangedAt = 0;
uint32_t wifiWait = 0;
uint32_t wifiBackoff = INITIAL_RETRY_MS;

uint32_t lastSampleAt = 0;
uint32_t lastSendAt = 0;
uint32_t sendWait = 0;
uint32_t sendBackoff = INITIAL_RETRY_MS;
uint32_t lastLoopAt = 0;
uint64_t uptimeMs = 0;
bool timeSynchronized = false;
bool transportConfigured = false;

uint32_t increaseBackoff(uint32_t delayMs)
{
  return min(delayMs * 2, MAX_RETRY_MS);
}

bool isAlphanumeric(char character)
{
  return (character >= '0' && character <= '9') ||
         (character >= 'A' && character <= 'Z') ||
         (character >= 'a' && character <= 'z');
}

bool validDeviceId()
{
  if (!isAlphanumeric(DEVICE_ID[0]))
  {
    return false;
  }

  for (const char character : DEVICE_ID)
  {
    if (character != '\0' && !isAlphanumeric(character) &&
        character != '_' && character != '.' && character != '-')
    {
      return false;
    }
  }
  return true;
}

bool validDeviceToken()
{
  if (sizeof(DEVICE_AUTH_TOKEN) != 44)
  {
    return false;
  }

  for (const char character : DEVICE_AUTH_TOKEN)
  {
    if (character != '\0' && !isAlphanumeric(character) &&
        character != '_' && character != '-')
    {
      return false;
    }
  }
  return true;
}

void updateWifi(uint32_t now)
{
  if (WiFi.status() == WL_CONNECTED)
  {
    if (wifiState != WifiState::Connected)
    {
      wifiState = WifiState::Connected;
      wifiBackoff = INITIAL_RETRY_MS;
      Serial.println("Wi-Fi connected");
    }
    return;
  }

  if (wifiState == WifiState::Connected)
  {
    wifiState = WifiState::Idle;
    wifiChangedAt = now;
    wifiWait = 0;
    Serial.println("Wi-Fi disconnected");
  }

  if (wifiState == WifiState::Connecting && now - wifiChangedAt >= WIFI_ATTEMPT_MS)
  {
    WiFi.disconnect(false, false);
    wifiState = WifiState::Idle;
    wifiChangedAt = now;
    wifiWait = wifiBackoff;
    wifiBackoff = increaseBackoff(wifiBackoff);
    Serial.printf("Wi-Fi attempt timed out, retry in %lu ms\n", static_cast<unsigned long>(wifiWait));
  }

  if (wifiState == WifiState::Idle && now - wifiChangedAt >= wifiWait)
  {
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    wifiState = WifiState::Connecting;
    wifiChangedAt = now;
    Serial.println("Connecting to Wi-Fi");
  }
}

void removeFront()
{
  queueHead = (queueHead + 1) % QUEUE_CAPACITY;
  --queueSize;
}

void collectReading()
{
  const float temperature = sensor.readTemperature();
  const float humidity = sensor.readHumidity();
  if (!isfinite(temperature) || !isfinite(humidity) ||
      temperature < -40 || temperature > 125 || humidity < 0 || humidity > 100)
  {
    Serial.printf("%s reading failed validation\n", SENSOR_MODEL);
    return;
  }

  Reading reading{};
  const int idLength = snprintf(
      reading.id, sizeof(reading.id), "%08lx%08lx%08lx-%08lx",
      static_cast<unsigned long>(bootNonce[0]), static_cast<unsigned long>(bootNonce[1]),
      static_cast<unsigned long>(bootNonce[2]), static_cast<unsigned long>(++sequence));

  char measuredAt[23] = "null";
  if (timeSynchronized)
  {
    const time_t timestamp = time(nullptr);
    tm utc{};
    if (gmtime_r(&timestamp, &utc) != nullptr)
    {
      if (strftime(measuredAt, sizeof(measuredAt), "\"%Y-%m-%dT%H:%M:%SZ\"", &utc) == 0)
      {
        strcpy(measuredAt, "null");
      }
    }
  }

  char signalStrength[5] = "null";
  if (wifiState == WifiState::Connected)
  {
    const int rssi = WiFi.RSSI();
    if (rssi >= -127 && rssi <= 0)
    {
      snprintf(signalStrength, sizeof(signalStrength), "%d", rssi);
    }
  }

  const int payloadLength = snprintf(
      reading.payload, sizeof(reading.payload),
      "{\"device_id\":\"%s\",\"reading_id\":\"%s\",\"sensor_model\":\"%s\","
      "\"measured_at\":%s,\"temperature_celsius\":%.2f,\"humidity_percent\":%.2f,"
      "\"wifi_rssi_dbm\":%s,\"uptime_seconds\":%lu,\"firmware_version\":\"%s\"}",
      DEVICE_ID, reading.id, SENSOR_MODEL, measuredAt, temperature, humidity,
      signalStrength, static_cast<unsigned long>(uptimeMs / 1000), FIRMWARE_VERSION);

  if (idLength < 0 || static_cast<size_t>(idLength) >= sizeof(reading.id) ||
      payloadLength < 0 || static_cast<size_t>(payloadLength) >= sizeof(reading.payload))
  {
    Serial.printf("Telemetry serialization failed, dropped=%lu\n", static_cast<unsigned long>(++dropped));
    return;
  }
  reading.length = static_cast<size_t>(payloadLength);

  if (queueSize == QUEUE_CAPACITY)
  {
    Serial.printf("Telemetry queue full, dropped %s, dropped=%lu\n",
                  queue[queueHead].id, static_cast<unsigned long>(++dropped));
    removeFront();
  }
  queue[(queueHead + queueSize) % QUEUE_CAPACITY] = reading;
  ++queueSize;
  Serial.printf("Queued %s, pending=%u\n", reading.id, static_cast<unsigned>(queueSize));
}

bool readAcceptance(HTTPClient &http)
{
  constexpr size_t BODY_LENGTH = sizeof(ACCEPTANCE_BODY) - 1;
  if (http.getSize() != static_cast<int>(BODY_LENGTH))
  {
    return false;
  }

  WiFiClient *stream = http.getStreamPtr();
  if (stream == nullptr)
  {
    return false;
  }
  const uint32_t startedAt = millis();
  size_t read = 0;
  while (read < BODY_LENGTH && millis() - startedAt < HTTP_TIMEOUT_MS)
  {
    const int character = stream->read();
    if (character < 0)
    {
      if (!stream->connected())
      {
        return false;
      }
      delay(1);
      continue;
    }
    if (character != ACCEPTANCE_BODY[read])
    {
      return false;
    }
    ++read;
  }
  return read == BODY_LENGTH;
}

bool sendReading(const Reading &reading)
{
  WiFiClient client;

  HTTPClient http;
  if (!http.begin(client, API_URL))
  {
    Serial.println("Could not initialize the HTTP endpoint");
    return false;
  }

  http.setTimeout(HTTP_TIMEOUT_MS);
  http.setReuse(false);
  http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("Authorization", String("Bearer ") + DEVICE_AUTH_TOKEN);

  const int status = http.POST(reinterpret_cast<const uint8_t *>(reading.payload), reading.length);
  const bool accepted = status == HTTP_CODE_OK && readAcceptance(http);
  http.end();

  if (!accepted)
  {
    Serial.printf("Reading %s unconfirmed, HTTP client result %d\n", reading.id, status);
  }
  return accepted;
}

void deliverPending(uint32_t now)
{
  if (!transportConfigured || wifiState != WifiState::Connected ||
      queueSize == 0 || now - lastSendAt < sendWait)
  {
    return;
  }

  const Reading &reading = queue[queueHead];
  if (sendReading(reading))
  {
    Serial.printf("Accepted %s, pending=%u\n", reading.id, static_cast<unsigned>(queueSize - 1));
    removeFront();
    sendBackoff = INITIAL_RETRY_MS;
    sendWait = SEND_SPACING_MS;
  }
  else
  {
    sendWait = sendBackoff;
    sendBackoff = increaseBackoff(sendBackoff);
  }
  lastSendAt = millis();
}
}  // namespace

void setup()
{
  Serial.begin(115200);
  sensor.begin();
  Serial.printf("\nDoghouse Monitor: %s initialized\n", SENSOR_MODEL);

  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(false);
  for (uint32_t &part : bootNonce)
  {
    part = ESP.random();
  }

  settimeofday_cb([](bool fromSntp) {
    if (fromSntp && !timeSynchronized)
    {
      timeSynchronized = true;
      Serial.println("NTP clock synchronized");
    }
  });
  configTime("UTC0", DOGHOUSE_NTP_SERVER);

  if (!validDeviceId() || !validDeviceToken() || strncmp(API_URL, "http://", 7) != 0)
  {
    Serial.println("HTTP delivery disabled: configure the device ID, token, and HTTP URL");
  }
  else
  {
    transportConfigured = true;
  }

  lastSampleAt = millis() - SAMPLE_INTERVAL_MS;
}

void loop()
{
  const uint32_t now = millis();
  uptimeMs += now - lastLoopAt;
  lastLoopAt = now;
  updateWifi(now);

  if (now - lastSampleAt >= SAMPLE_INTERVAL_MS)
  {
    lastSampleAt = now;
    collectReading();
  }

  deliverPending(now);
  delay(1);
}
