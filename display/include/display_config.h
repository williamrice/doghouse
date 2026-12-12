#pragma once

#if !defined(DOGHOUSE_DISPLAY_DEMO) && __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

static_assert(DISPLAY_POLL_MS > 0 && DISPLAY_POLL_MS <= 3600000UL);
static_assert(DISPLAY_STALE_SECONDS > 0);

bool displayConfigured();
