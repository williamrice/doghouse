# Doghouse Monitor

Doghouse Monitor stores authenticated temperature and humidity readings in PostgreSQL. The [hardware guide](docs/hardware.md) covers the ESP8266 and DHT11 setup.

## Configuration files

| Local file | Purpose |
| --- | --- |
| `.env` at the repository root | Docker Compose settings, including `POSTGRES_PASSWORD`. Copy [.env.example](.env.example). |
| `backend/.env` | Backend settings used by the API, Alembic, and the device commands. Copy [backend/.env.example](backend/.env.example). |

Both local files are ignored by Git. The startup script uses `backend/` as its working directory. Run Alembic and device commands from `backend/` as well. Environment variables supplied by the process take precedence over values in the file.

## Start local PostgreSQL

Install Docker with Compose. From the repository root, copy `.env.example` to `.env` and set a local development password before starting the database:

```bash
docker compose up -d --wait db
```

Use database `doghouse` and user `doghouse` at `127.0.0.1:5432`. The named volume persists PostgreSQL 18 data across container recreation. Use `docker compose down` to stop the database while retaining the volume.

### Enable durable telemetry

Copy `backend/.env.example` to `backend/.env`. The included `DOGHOUSE_DATABASE_DSN` points to the local Compose database. Set `DOGHOUSE_DATABASE_PASSWORD` in `backend/.env` to the same value as `POSTGRES_PASSWORD` in the root `.env`.

```bash
cd backend
uv run --locked alembic upgrade head
uv run --locked python -m doghouse.devices register doghouse-01
./scripts/start.sh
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

The PostgreSQL smoke test runs when `DOGHOUSE_TEST_DATABASE_DSN` points to a fresh, disposable PostgreSQL 18 database. It applies migrations and leaves test rows there. CI supplies a disposable database automatically.

From the repository root, validate Compose with `docker compose --env-file .env.example config --quiet`. The [hardware setup](docs/hardware.md) shows the firmware build command used by CI.
