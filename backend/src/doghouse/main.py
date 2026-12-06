import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from time import perf_counter
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request, Security
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from psycopg import Error
from psycopg_pool import AsyncConnectionPool, PoolTimeout, TooManyRequests

from doghouse.auth import SignInRequired, configure_auth, sign_in_required
from doghouse.auth import router as auth_router
from doghouse.config import Settings
from doghouse.dashboard import router as dashboard_router
from doghouse.database.telemetry import (
    ReadingConflict,
    UnauthorizedDevice,
    configure_connection,
    store_reading,
)
from doghouse.telemetry import TelemetryReading
from doghouse.web_templates import FRONTEND

logger = logging.getLogger("uvicorn.error.doghouse")
bearer_token = HTTPBearer(auto_error=False)
database_errors = (Error, PoolTimeout, TooManyRequests)
max_telemetry_bytes = 4096


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    settings = Settings()
    app.state.display_timezone = ZoneInfo(settings.display_timezone)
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


app = FastAPI(title="Doghouse Monitor", lifespan=lifespan)
app.mount(
    "/static",
    StaticFiles(directory=FRONTEND / "static", check_dir=False),
    name="dashboard-static",
)
app.include_router(dashboard_router)
app.include_router(auth_router)
app.add_exception_handler(SignInRequired, sign_in_required)


@app.middleware("http")
async def limit_telemetry_body(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    is_telemetry = (
        request.method == "POST" and request.url.path.rstrip("/") == "/api/v1/telemetry"
    )
    if is_telemetry:
        content_length = request.headers.get("content-length", "")
        if (
            "transfer-encoding" in request.headers
            or not content_length.isascii()
            or not content_length.isdecimal()
        ):
            logger.warning("event=telemetry.rejected reason=invalid_content_length")
            return JSONResponse(
                {"detail": "A valid Content-Length is required"}, status_code=411
            )
        if len(content_length) > 10 or int(content_length) > max_telemetry_bytes:
            logger.warning("event=telemetry.rejected reason=body_too_large")
            return JSONResponse(
                {"detail": "Telemetry body is too large"}, status_code=413
            )
    response = await call_next(request)
    if is_telemetry and response.status_code == 422:
        logger.warning("event=telemetry.rejected reason=invalid_payload")
    return response


@app.get("/health/live")
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready")
async def readiness(request: Request) -> dict[str, str]:
    pool: AsyncConnectionPool = request.app.state.pool
    try:
        async with pool.connection() as conn:
            cursor = await conn.execute(
                """
                SELECT NOT current_setting('transaction_read_only')::boolean
                    AND has_table_privilege('sensor_readings', 'SELECT')
                    AND has_table_privilege('sensor_readings', 'INSERT')
                    AND has_column_privilege('devices', 'device_id', 'SELECT')
                    AND has_column_privilege('devices', 'token_digest', 'SELECT')
                    AND has_any_column_privilege('devices', 'UPDATE')
                """
            )
            if await cursor.fetchone() != (True,):
                raise HTTPException(status_code=503, detail="Database is not ready")
    except database_errors as exc:
        raise HTTPException(status_code=503, detail="Database is not ready") from exc
    return {"status": "ok"}


@app.post(
    "/api/v1/telemetry",
    responses={
        401: {"description": "Missing or invalid device credential"},
        409: {"description": "Reading ID already has a different payload"},
        411: {"description": "Content-Length required"},
        413: {"description": "Telemetry body exceeds 4 KiB"},
        503: {"description": "Telemetry storage unavailable"},
    },
)
async def receive_telemetry(
    request: Request,
    reading: TelemetryReading,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer_token)],
) -> dict[str, bool]:
    pool: AsyncConnectionPool = request.app.state.pool
    received_at = datetime.now(UTC)
    if credentials is None:
        logger.warning("event=telemetry.rejected reason=missing_credentials")
        raise unauthorized()
    started = perf_counter()
    try:
        result = await store_reading(
            pool, reading, credentials.credentials, received_at
        )
    except UnauthorizedDevice as exc:
        logger.warning("event=telemetry.rejected reason=invalid_credentials")
        raise unauthorized() from exc
    except ReadingConflict as exc:
        logger.warning(
            "event=telemetry.rejected reason=reading_conflict device=%s reading_id=%s",
            reading.device_id,
            reading.reading_id,
        )
        raise HTTPException(
            status_code=409, detail="Reading ID already exists with different data"
        ) from exc
    except database_errors as exc:
        logger.warning(
            "event=telemetry.storage_unavailable received_at=%s error=%s storage_ms=%.1f",
            received_at.isoformat(),
            type(exc).__name__,
            (perf_counter() - started) * 1000,
        )
        raise HTTPException(
            status_code=503, detail="Telemetry storage unavailable"
        ) from exc

    delay = (
        f"{(received_at - reading.measured_at).total_seconds():.1f}"
        if reading.measured_at is not None
        else "unknown"
    )
    logger.info(
        "event=telemetry.%s device=%s reading_id=%s upload_delay_s=%s storage_ms=%.1f received_at=%s",
        result,
        reading.device_id,
        reading.reading_id,
        delay,
        (perf_counter() - started) * 1000,
        received_at.isoformat(),
    )
    return {"accepted": True}


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Invalid device credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
