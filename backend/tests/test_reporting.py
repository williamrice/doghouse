import asyncio
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg import connect
from psycopg.conninfo import conninfo_to_dict
from psycopg_pool import AsyncConnectionPool

from doghouse.auth import Session, require_session
from doghouse.dashboard import PERIODS, view_data
from doghouse.database.dashboard import read_dashboard
from doghouse.main import app


def test_reporting_keeps_gaps_and_compares_fresh_readings(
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
    command.upgrade(
        Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "heads"
    )
    now = datetime.now(UTC)
    measured = now - timedelta(minutes=2)
    with connect(dsn) as conn:
        conn.execute("INSERT INTO devices (device_id) VALUES ('reporting-device')")
        with conn.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO sensor_readings (
                    device_id, reading_id, sensor_model, measured_at, received_at,
                    temperature_celsius, humidity_percent
                ) VALUES ('reporting-device', %s, 'DHT11', %s, %s, %s, 60)
                """,
                [
                    ("past", now - timedelta(hours=3), now - timedelta(hours=3), 10),
                    ("recent", measured, measured, 20),
                    ("unknown", None, now, 50),
                ],
            )
        conn.execute(
            """
            INSERT INTO weather_collections (kind, scheduled_at, retrieved_at)
            VALUES ('current', %s, %s), ('current', %s, %s)
            """,
            (measured, measured, now, now),
        )
        conn.execute(
            """
            INSERT INTO weather_points (
                kind, scheduled_at, valid_at, temperature_celsius, humidity_percent, details
            ) VALUES ('current', %s, %s, 9, 67, '{}'),
                     ('current', %s, %s, 10, 68, '{}')
            """,
            (measured, measured, now, measured),
        )

    async def verify_history() -> None:
        pool: AsyncConnectionPool = AsyncConnectionPool(dsn, open=False, min_size=1)
        async with pool:
            results = await read_dashboard(
                pool, "reporting-device", now, start=now - timedelta(days=1)
            )
        indoor = [row for row in results.history if row.series == "indoor"]
        outdoor = [row for row in results.history if row.series == "outdoor"]
        assert len(indoor) <= 49
        assert [row.temperature for row in indoor if row.temperature is not None] == [
            10,
            20,
        ]
        assert any(row.temperature is None for row in indoor)
        assert [row.temperature for row in outdoor if row.temperature is not None] == [
            10
        ]
        assert (
            indoor[0].period_minimum,
            indoor[0].period_average,
            indoor[0].period_maximum,
        ) == (10, 15, 20)
        assert results.last_seen == now
        zone = ZoneInfo("America/New_York")
        assert view_data(results, PERIODS["day"], now, zone)["difference"] == 18.0
        assert results.outdoor is not None
        earlier_weather = replace(
            results.outdoor, observed_at=now - timedelta(minutes=18)
        )
        assert (
            view_data(
                replace(results, outdoor=earlier_weather), PERIODS["day"], now, zone
            )["difference"]
            is None
        )

    asyncio.run(verify_history())

    session = Session(uuid4(), uuid4(), "test-csrf")
    monkeypatch.setitem(app.dependency_overrides, require_session, lambda: session)
    with TestClient(app) as client:
        response = client.get(
            "/", params={"device": "reporting-device", "period": "week"}
        )
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert "reporting-device" in response.text
        assert client.get("/static/dashboard.css").status_code == 200
        current = client.get(
            "/dashboard/conditions", params={"device": "reporting-device"}
        )
        assert current.status_code == 200
        assert (
            "Last reading" in current.text and "Temperature history" not in current.text
        )
