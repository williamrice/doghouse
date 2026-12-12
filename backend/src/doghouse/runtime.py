from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from psycopg_pool import AsyncConnectionPool

from doghouse.auth import configure_auth
from doghouse.config import Settings
from doghouse.database.telemetry import configure_connection


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    settings = Settings()
    app.state.display_timezone = ZoneInfo(settings.display_timezone)
    app.state.display_device_id = settings.display_device_id
    app.state.display_read_token = settings.display_read_token
    app.state.dashboard_auth = await configure_auth(
        settings.session_secret.get_secret_value() if settings.session_secret else None,
        settings.session_cookie_secure,
    )
    async with AsyncConnectionPool(
        settings.require_database_dsn(),
        open=False,
        min_size=1,
        max_size=4,
        max_waiting=16,
        timeout=3,
        kwargs={"connect_timeout": 3},
        configure=configure_connection,
        name="doghouse-telemetry",
    ) as pool:
        app.state.pool = pool
        yield
