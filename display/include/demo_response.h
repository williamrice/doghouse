#pragma once

#include <time.h>

// Fixed clock so the screen stays in the selected freshness state while tuning.
constexpr time_t demoNow = 1797118200;
constexpr char demoResponse[] = R"json({
  "device_id": "doghouse-01",
  "temperature_f": 65.4,
  "humidity_percent": 58.0,
  "measured_at_unix": 1797118170
})json";
