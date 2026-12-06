#include <Arduino.h>
#include <DHT.h>
#include <ESP8266WiFi.h>
#ifdef DOGHOUSE_BUILD_WITH_PLACEHOLDERS
#include "secrets.example.h"
#else
#include "secrets.h"
#endif
#include <ESP8266HTTPClient.h>
#include <WiFiClient.h>

constexpr uint8_t DHT_PIN = D2;
constexpr uint8_t DHT_TYPE = DHT11;

DHT dht(DHT_PIN, DHT_TYPE);

void setup()
{
  Serial.begin(115200);
  dht.begin();

  Serial.println("\nDoghouse Monitor");
  Serial.println("DHT11 initialized");

  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  Serial.print("Connecting to WiFi");

  while (WiFi.status() != WL_CONNECTED)
  {
    delay(500);
    Serial.print(".");
  }

  Serial.println("\nWiFi connected");

  Serial.print("IP address: ");
  Serial.println(WiFi.localIP());

  Serial.printf("Signal strength: %d dBm\n", static_cast<int>(WiFi.RSSI()));
}

void loop()
{
  float temperature = dht.readTemperature();
  float humidity = dht.readHumidity();

  if (isnan(temperature) || isnan(humidity))
  {
    Serial.println("Failed to read DHT11");
    delay(5000);
    return;
  }

  if (WiFi.status() == WL_CONNECTED)
  {
    WiFiClient client;
    HTTPClient http;

    if (http.begin(client, API_URL))
    {
      http.setTimeout(5000);
      http.addHeader("Content-Type", "application/json");

      char payload[256];

      snprintf(
          payload,
          sizeof(payload),
          "{"
          "\"device_id\":\"doghouse-01\","
          "\"sensor_model\":\"DHT11\","
          "\"temperature_celsius\":%.2f,"
          "\"humidity_percent\":%.2f"
          "}",
          temperature,
          humidity);

      Serial.println(payload);

      int status = http.POST(String(payload));

      Serial.printf("HTTP status: %d\n", status);

      http.end();
    }
  }
  else
  {
    Serial.println("WiFi disconnected");
  }

  delay(5000);
}