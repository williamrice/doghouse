# Doghouse Monitor

An ESP8266 and DHT11 send temperature and humidity to a local FastAPI service. The current prototype logs readings and acknowledges them without saving them.

## Run the prototype

Install [uv](https://docs.astral.sh/uv/), then run from the repository root:

```bash
./backend/scripts/start.sh
```

For the ESP8266, pass `--host` followed by the computer's LAN IPv4 address to the startup script. Use that same address in the firmware configuration. Limit access to your trusted development LAN. The prototype accepts unauthenticated HTTP and should stay off the public internet. See the [hardware setup](docs/hardware.md) for wiring and firmware configuration.

## Start local PostgreSQL

Install Docker with Compose. From the repository root, copy `.env.example` to `.env` and set a local development password before starting the database:

```bash
docker compose up -d --wait db
```

Use database `doghouse` and user `doghouse` at `127.0.0.1:5432`. The named volume persists PostgreSQL 18 data across container recreation. Use `docker compose down` to stop the database while retaining the volume. The current API can run independently of PostgreSQL.

## Development checks

From `backend/` after a locked sync:

```bash
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pyright
uv run --locked pytest
```

From the repository root, validate Compose with `docker compose --env-file .env.example config --quiet`. The [hardware setup](docs/hardware.md) shows the firmware build command used by CI.
