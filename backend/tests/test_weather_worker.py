import asyncio
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from procrastinate.jobs import Status
from psycopg import connect
from psycopg.conninfo import conninfo_to_dict

from doghouse.weather.worker import WeatherSettings, create_worker


def test_weather_worker_retries_and_retains_forecast_snapshots(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dsn = os.environ.get("DOGHOUSE_TEST_DATABASE_DSN")
    if not dsn:
        pytest.skip(
            "Set DOGHOUSE_TEST_DATABASE_DSN to a disposable PostgreSQL database"
        )
    monkeypatch.setenv("DOGHOUSE_DATABASE_DSN", dsn)
    password = conninfo_to_dict(dsn).get("password")
    if password is not None:
        monkeypatch.setenv("DOGHOUSE_DATABASE_PASSWORD", str(password))
    monkeypatch.setenv("DOGHOUSE_OPENWEATHER_API_KEY", "synthetic-key")
    monkeypatch.setenv("DOGHOUSE_WEATHER_LATITUDE", "0")
    monkeypatch.setenv("DOGHOUSE_WEATHER_LONGITUDE", "0")
    monkeypatch.setenv("DOGHOUSE_WEATHER_CURRENT_CRON", "0 0 29 2 *")
    monkeypatch.setenv("DOGHOUSE_WEATHER_FORECAST_CRON", "0 0 29 2 *")
    command.upgrade(
        Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "heads"
    )

    calls = 0
    point = {
        "dt": 1797000000,
        "main": {"temp": 4.5, "feels_like": 3, "humidity": 81, "pressure": 1010},
        "rain": {"3h": 0.3},
    }

    def provider(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        assert request.url.path == "/data/2.5/forecast"
        assert request.url.params["units"] == "metric"
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "120"})
        return httpx.Response(200, json={"list": [point]})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
            app = create_worker(WeatherSettings(), client)  # pyright: ignore[reportCallIssue]
            async with app.open_async():
                task = app.tasks["weather.forecast"]
                job_id = await task.defer_async(timestamp=1796990000)
                requested_at = datetime.now(UTC)
                await app.run_worker_async(wait=False, install_signal_handlers=False)
                assert await app.job_manager.get_job_status_async(job_id) == Status.TODO
                with connect(dsn) as conn:
                    retry = conn.execute(
                        "SELECT scheduled_at FROM procrastinate_jobs WHERE id = %s",
                        (job_id,),
                    ).fetchone()
                    assert retry and retry[0] >= requested_at + timedelta(seconds=120)
                    conn.execute("UPDATE weather_request_budget SET retry_after = NULL")
                    conn.execute(
                        "UPDATE procrastinate_jobs SET scheduled_at = now() WHERE id = %s",
                        (job_id,),
                    )
                await app.run_worker_async(wait=False, install_signal_handlers=False)
                assert (
                    await app.job_manager.get_job_status_async(job_id)
                    == Status.SUCCEEDED
                )
                await task.defer_async(timestamp=1796990000)
                await task.defer_async(timestamp=1796993600)
                await app.run_worker_async(wait=False, install_signal_handlers=False)

    asyncio.run(run())
    assert calls == 3
    with connect(dsn) as conn:
        rows = conn.execute(
            "SELECT valid_at, temperature_celsius FROM weather_points WHERE kind = 'forecast' ORDER BY scheduled_at"
        ).fetchall()
    assert rows == [(datetime.fromtimestamp(point["dt"], UTC), 4.5)] * 2
