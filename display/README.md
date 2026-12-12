# Doghouse display

Phase 1 runs on the original micro-USB ESP32-2432S028 Cheap Yellow Display. It
shows indoor temperature and humidity for one configured sensor, with separate
Wi-Fi, API, and sensor freshness indicators. The display keeps the last valid
values in RAM through connection failures and marks them stale. After reboot it
waits for a reading.

## Backend

Run the existing dashboard service (`doghouse.dashboard_server:app`). Set
`DOGHOUSE_DISPLAY_DEVICE_ID` to the sensor ID (default `doghouse-01`) and set
`DOGHOUSE_DISPLAY_READ_TOKEN` to a separately generated `openssl rand -hex 32`
value. The token is available through the environment or the mounted secret
file with the same name. Leave it unset to keep the endpoint disabled.

Expose only `GET /api/v1/display/<configured-device-id>` through the HTTPS
reverse proxy to the dashboard service and preserve the Authorization header.
For staging, use a test backend and a hostname covered by its TLS certificate.
The production hostname requires the updated backend and proxy allowlist before
the display can read it.

### API contract

`GET /api/v1/display/{device_id}` requires `Authorization: Bearer <display token>`.
It sends a small JSON response with `Cache-Control: no-store` and a
`Content-Length` header. For example:

```json
{
  "device_id": "doghouse-01",
  "temperature_f": 65.4,
  "humidity_percent": 58.0,
  "measured_at_unix": 1797118200
}
```

`measured_at_unix` is UTC Unix time in seconds, or null when the measurement
time is unknown. All three reading fields are null if the sensor has no usable
reading. The endpoint returns 401 for invalid credentials, 404 when disabled
or when the authenticated client requests a different device, and 503 when
the database is unavailable.

## Configure and build

From `display/`, copy `include/secrets.example.h` to `include/secrets.h`.
Set your 2.4 GHz Wi-Fi credentials, HTTPS base URL (no trailing slash), device
ID, and the display token. Put the trusted root CA for that hostname in
`DISPLAY_ROOT_CA` as a PEM string. Use the issuer's published root CA or your own
staging CA. The display syncs its clock via NTP before attempting HTTPS.

The default poll interval is 30 seconds and the default sensor freshness
window is five minutes. The initial build works with the placeholder header
and displays a configuration prompt. The real header is gitignored.

```sh
pio run
```

## Upload and verify on the CYD

With the CYD connected at `/dev/ttyUSB0`, explicitly upload the build and open
the serial monitor. Close any existing serial monitor before uploading.

```sh
pio run -e esp32dev -t upload
pio device monitor -e esp32dev
```

1. Look for `Wi-Fi connected` and `Sensor reading received` in the serial
   monitor. Compare temperature and humidity on the CYD with the dashboard
   for the same sensor.
2. Interrupt the CYD's Wi-Fi and check that the values remain visible with
   a stale indicator. Restore Wi-Fi and confirm that polling resumes.
3. With the API reachable, check that a reading older than the freshness
   window is marked stale while the API still shows online.

The original TFT pin mapping and SPI compatibility flags are configured in
`platformio.ini`. The TFT library may warn about the unconfigured touch chip
select. Touch support is a later phase.

## Demo mode

Use the `esp32dev-demo` environment to preview the dashboard on the CYD with
mock JSON. It uses the same response parser and renderer as the live build.
The footer identifies demo mode. Wi-Fi, the backend, and `secrets.h` are
unneeded.

Edit [the mock response](include/demo_response.h), then build from `display/`:

```sh
pio run -e esp32dev-demo
```

When you're ready to preview on the CYD, upload the demo build:

```sh
pio run -e esp32dev-demo -t upload
```

The demo clock is fixed so the chosen display state stays on screen. To preview
stale data, set `measured_at_unix` at least 300 seconds before `demoNow`. Set it
to `null` to preview unknown measurement time, or set all three reading
fields to `null` to preview the empty state. Rebuild and upload after edits.
Use `-e esp32dev` to return to live firmware.
