# Doghouse Monitor

Doghouse Monitor stores authenticated temperature and humidity readings in PostgreSQL. The [hardware guide](docs/hardware.md) covers the ESP8266 and DHT11 setup.

## Local configuration

Copy [backend/.env.example](backend/.env.example) to `backend/.env` and set
`DOGHOUSE_DATABASE_PASSWORD` to your local database password. This Git-ignored
file is shared by Docker Compose, the API, the worker, Alembic, and device
commands. Run direct backend commands from `backend/`; the startup scripts
change to that directory automatically. Process environment variables take
precedence over file values.

## Start local PostgreSQL

From `backend/`, run:

```bash
docker compose up -d --wait db
```

Use database `doghouse` and user `doghouse` at `127.0.0.1:5432`. The named
volume persists PostgreSQL 18 data across container recreation. Run
`docker compose down` from `backend/` to stop the database and keep its volume.

### Enable durable telemetry

The example `DOGHOUSE_DATABASE_DSN` points to the local Compose database.

```bash
cd backend
./scripts/run-migration.sh
uv run --locked python -m doghouse.devices register doghouse-01
./scripts/start-api.sh
```

The registration command prints the device token once. Copy it directly into private device configuration. Use the same command with `rotate` to replace the token or `revoke` to disable it. The registry retains device and reading history after revocation.

The startup script listens at `127.0.0.1:8080` by default.

`POST /api/v1/telemetry` requires a device-specific `Authorization: Bearer ...` header and a stable `reading_id` in addition to the original four fields. An identical replay returns the same acceptance response. Reuse with different data returns HTTP 409. Include `measured_at` with a timezone offset when synchronized, or omit it when unknown. The API records receipt time separately. Optional metadata is `wifi_rssi_dbm`, `uptime_seconds`, and `firmware_version`. Requests require a Content-Length and a JSON body of at most 4 KiB.

`GET /health/live` checks the process. `GET /health/ready` checks the migrated tables, write availability, and the database permissions needed for ingestion. For ESP8266 delivery, follow the [hardware guide](docs/hardware.md) to configure the LAN address and device credentials.

## Development checks

From `backend/` after a locked sync:

```bash
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pyright
uv run --locked pytest
```

The PostgreSQL integration tests run when `DOGHOUSE_TEST_DATABASE_DSN` points to a fresh, disposable PostgreSQL 18 database. They apply migrations and leave test rows there. CI supplies a disposable database automatically.

From `backend/`, validate Compose with `docker compose --env-file .env.example config --quiet`. The [hardware setup](docs/hardware.md) shows the firmware build command used by CI.

## Collect outdoor weather

Set `DOGHOUSE_OPENWEATHER_API_KEY`, `DOGHOUSE_WEATHER_LATITUDE`, and
`DOGHOUSE_WEATHER_LONGITUDE` in the ignored `backend/.env`. From `backend/`,
apply both migration branches with `./scripts/run-migration.sh`, then
run the independent worker:

```bash
./scripts/start-worker.sh
```

The worker uses OpenWeather's free current conditions and five-day, three-hour
forecast endpoints. Its schedules default to every five minutes and hourly,
respectively. Override them with UTC cron expressions in
`DOGHOUSE_WEATHER_CURRENT_CRON` and `DOGHOUSE_WEATHER_FORECAST_CRON`. Each
forecast collection keeps the retrieval time and the validity time of each
forecast point.

Each attempt counts toward a PostgreSQL-backed daily limit, including retries.
The default limit is 1,600 Doghouse requests per UTC day. The default schedules
use 312 before retries, plus 96 from one continuously running Waybar instance.
Set a lower `DOGHOUSE_WEATHER_DAILY_CALL_LIMIT` if other clients or your account
limit require it. The worker honors provider cooldowns and requeues jobs
abandoned by stalled workers.

To investigate exhausted jobs, inspect worker logs and query the
`procrastinate_jobs` table for failed `weather.current` or `weather.forecast`
jobs. After resolving the cause, enqueue a replay with
`./scripts/start-worker.sh --replay JOB_ID`. A completed slot is skipped. A previously uncollected slot
records the actual time of retrieval.

## Set up dashboard accounts

Set `DOGHOUSE_SESSION_SECRET` in `backend/.env` to a private value generated
with `openssl rand -hex 32`. For local testing over plain HTTP only, set
`DOGHOUSE_SESSION_COOKIE_SECURE=false`. Keep secure cookies enabled when
serving the dashboard over HTTPS.

From `backend/`, apply migrations and provision accounts:

```bash
./scripts/run-migration.sh
uv run --locked python -m doghouse.accounts seed-admin admin
uv run --locked python -m doghouse.accounts create-user household
```

Both commands prompt for passwords. The default minimum is 15 characters and
the maximum is 128. For local testing, set `DOGHOUSE_MIN_PASSWORD_LENGTH=8`
in `backend/.env`. Re-running the admin seed preserves the existing account and password. The dashboard has
no public signup. A session lasts 24 hours, and sign-out invalidates it
immediately. ESP8266 telemetry still uses its device token.

When deploying behind Caddy, expose the dashboard routes, `GET /login`, and
`POST /login` and `POST /logout`. Trust forwarded client addresses only from
the configured reverse proxy so per-client login limits use the correct address.

## Open the dashboard

Apply migrations with `./backend/scripts/run-migration.sh` and start the API.
For phone access, bind the API to your PC's trusted LAN address:

```bash
./backend/scripts/start-api.sh --host <PC_LAN_IP>
```

For this local HTTP test, set `DOGHOUSE_SESSION_COOKIE_SECURE=false` before
starting the API. On your phone, join the same LAN and open
`http://<PC_LAN_IP>:8080/`.
The dashboard requires a household account. The weather worker can run independently. The browser loads Chart.js and HTMX from jsDelivr. The dashboard's own styles
and scripts are served by FastAPI.

The 24-hour, 7-day, and 30-day views show temperature and humidity history.
Current readings refresh once a minute. Missing history intervals stay empty. Temperatures are presented in Fahrenheit and
times default to Eastern time. Override the time zone with
`DOGHOUSE_DISPLAY_TIMEZONE` in `backend/.env`. Inside/outside differences
require fresh readings within 15 minutes of one another. Indoor measurements
and device receipts become stale after five minutes, and outdoor observations
become stale after 30 minutes.


## Read telemetry logs

The API logs new readings and duplicate retries with the same reading ID shown
in the ESP8266 serial monitor. `upload_delay_s` is the time between measurement
and receipt. It displays `unknown` when the device had no timestamp.
`storage_ms` measures the database operation, including pool acquisition and
commit on success. Rejected requests and storage failures log a reason without
logging device tokens, request bodies, or measurements.

## Server image and releases

A pushed `vMAJOR.MINOR.PATCH` tag triggers CI and publishes a versioned Linux
AMD64 image to the private GitHub Container Registry. See the
[server release and Warhome handoff](docs/deployment.md) for local image checks
and deployment details.

The optional [ESP32 display](display/README.md) reads indoor temperature and
humidity from the dashboard service.
