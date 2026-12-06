import asyncio
import logging
from datetime import UTC, datetime, timedelta
from random import randint

import httpx
from croniter import croniter
from procrastinate import App, BaseRetryStrategy, PsycopgConnector, RetryDecision
from procrastinate.exceptions import JobAborted
from procrastinate.jobs import Job, Status
from psycopg import OperationalError
from psycopg_pool import PoolTimeout
from pydantic import Field, SecretStr, field_validator

from doghouse.config import Settings
from doghouse.weather.provider import RetryableWeatherError, WeatherKind, fetch_weather
from doghouse.weather.store import (
    already_collected,
    record_cooldown,
    reserve_request,
    save_collection,
)


class WeatherSettings(Settings):
    openweather_api_key: SecretStr
    weather_latitude: float = Field(ge=-90, le=90)
    weather_longitude: float = Field(ge=-180, le=180)
    weather_current_cron: str = "*/5 * * * *"
    weather_forecast_cron: str = "0 * * * *"
    weather_daily_call_limit: int = Field(default=1600, ge=1, le=1904)

    @field_validator("openweather_api_key")
    @classmethod
    def validate_api_key(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("Provide a non-empty OpenWeather API key")
        return value

    @field_validator("weather_current_cron", "weather_forecast_cron")
    @classmethod
    def validate_schedule(cls, value: str) -> str:
        if len(value.split()) != 5 or not croniter.is_valid(value):
            raise ValueError("Use a valid five-field UTC cron expression")
        return value


MAX_RETRIES = 3


class WeatherRetry(BaseRetryStrategy):
    def get_retry_decision(
        self, *, exception: BaseException, job: Job
    ) -> RetryDecision | None:
        if (
            not isinstance(
                exception,
                (
                    RetryableWeatherError,
                    OperationalError,
                    PoolTimeout,
                    JobAborted,
                    asyncio.CancelledError,
                ),
            )
            or job.attempts >= MAX_RETRIES
        ):
            return None

        retry_at = datetime.now(UTC) + timedelta(
            seconds=15 * 2**job.attempts + randint(0, 10)
        )
        if (
            isinstance(exception, RetryableWeatherError)
            and exception.retry_at is not None
        ):
            retry_at = max(retry_at, exception.retry_at)
        return RetryDecision(retry_at=retry_at)


def create_worker(settings: WeatherSettings, client: httpx.AsyncClient) -> App:
    connector = PsycopgConnector(
        conninfo=settings.require_database_dsn(),
        min_size=1,
        max_size=4,
        kwargs={"connect_timeout": 3},
    )
    app = App(connector=connector)

    async def collect(kind: WeatherKind, timestamp: int) -> None:
        scheduled_at = datetime.fromtimestamp(timestamp, UTC)
        pool = connector.pool
        if await already_collected(pool, kind, scheduled_at):
            return
        await reserve_request(pool, settings.weather_daily_call_limit)
        try:
            points = await fetch_weather(
                client,
                kind,
                settings.openweather_api_key.get_secret_value(),
                settings.weather_latitude,
                settings.weather_longitude,
            )
        except RetryableWeatherError as exc:
            if exc.retry_at is not None:
                await record_cooldown(pool, exc.retry_at)
            raise
        await save_collection(pool, kind, scheduled_at, datetime.now(UTC), points)

    @app.periodic(cron=settings.weather_current_cron)
    @app.task(
        name="weather.current",
        lock="weather.current",
        lock_mode="mutex",
        retry=WeatherRetry(),
    )
    async def current(timestamp: int) -> None:
        await collect("current", timestamp)

    @app.periodic(cron=settings.weather_forecast_cron)
    @app.task(
        name="weather.forecast",
        lock="weather.forecast",
        lock_mode="mutex",
        retry=WeatherRetry(),
    )
    async def forecast(timestamp: int) -> None:
        await collect("forecast", timestamp)

    @app.periodic(cron="*/5 * * * *")
    @app.task(name="weather.recover_stalled", queueing_lock="weather.recover_stalled")
    async def recover_stalled(timestamp: int) -> None:
        del timestamp
        for job in await app.job_manager.get_stalled_jobs():
            if job.task_name not in app.tasks:
                continue
            if job.attempts >= MAX_RETRIES:
                await app.job_manager.finish_job(job, Status.FAILED, delete_job=False)
            else:
                await app.job_manager.retry_job(job)

    return app


async def run(replay: int | None = None) -> None:
    logging.basicConfig(level=logging.INFO)
    # HTTPX's INFO request lines include the provider key in the query string.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = WeatherSettings()  # pyright: ignore[reportCallIssue]
    async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=3)) as client:
        app = create_worker(settings, client)
        async with app.open_async():
            if replay is None:
                await app.run_worker_async(concurrency=1, shutdown_graceful_timeout=15)
                return

            failed = await app.job_manager.list_jobs_async(
                id=replay, status=Status.FAILED.value
            )
            if not any(
                job.task_name in {"weather.current", "weather.forecast"}
                for job in failed
            ):
                raise SystemExit("Provide the ID of a failed weather collection job.")
            await app.job_manager.retry_job_by_id_async(replay, datetime.now(UTC))
