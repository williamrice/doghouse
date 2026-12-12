#pragma once

#include <time.h>

struct Reading {
  float temperatureF;
  float humidityPercent;
  time_t measuredAt;  // Zero means the sensor's measurement time is unknown.
};

enum class FetchResult { Failed, NoReading, ReadingAvailable };

// Only updates reading after a complete, validated response for this sensor.
FetchResult fetchReading(Reading &reading);
