import logging
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg import connect
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from doghouse.main import app


def test_postgres_telemetry_contract(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="uvicorn.error.doghouse")
    dsn = os.environ.get("DOGHOUSE_TEST_DATABASE_DSN")
    if not dsn:
        pytest.skip(
            "Set DOGHOUSE_TEST_DATABASE_DSN to a disposable PostgreSQL database"
        )
    params = conninfo_to_dict(dsn)
    password = params.pop("password", None)
    monkeypatch.setenv("DOGHOUSE_DATABASE_DSN", make_conninfo("", **params))
    if password is not None:
        monkeypatch.setenv("DOGHOUSE_DATABASE_PASSWORD", str(password))

    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 503
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        command.upgrade(config, "heads")
        assert client.get("/health/ready").status_code == 200

        token = subprocess.check_output(
            [sys.executable, "-m", "doghouse.devices", "register", "synthetic-device"],
            text=True,
        ).strip()
        payload = {
            "device_id": "synthetic-device",
            "reading_id": "boot-1-reading-1",
            "sensor_model": "DHT11",
            "temperature_celsius": -2.5,
            "humidity_percent": 61.5,
            "measured_at": "2026-01-01T09:00:00-05:00",
            "wifi_rssi_dbm": -61,
        }
        headers = {"Authorization": f"Bearer {token}"}
        endpoint = "/api/v1/telemetry"
        assert client.post(endpoint, json=payload).status_code == 401
        missing_id = {
            key: value for key, value in payload.items() if key != "reading_id"
        }
        assert (
            client.post(endpoint, json=missing_id, headers=headers).status_code == 422
        )
        wrong_device = {**payload, "device_id": "unregistered-device"}
        assert (
            client.post(endpoint, json=wrong_device, headers=headers).status_code == 401
        )
        invalid_reading = {**payload, "humidity_percent": 101}
        assert (
            client.post(endpoint, json=invalid_reading, headers=headers).status_code
            == 422
        )

        invalid_time = {**payload, "measured_at": "0001-01-01T00:00:00+01:00"}
        assert (
            client.post(endpoint, json=invalid_time, headers=headers).status_code == 422
        )
        invalid_label = {**payload, "sensor_model": "DHT\x0011"}
        assert (
            client.post(endpoint, json=invalid_label, headers=headers).status_code
            == 422
        )

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(
                client.post, endpoint, json=payload, headers=headers
            )
            second = executor.submit(
                client.post, endpoint, json=payload, headers=headers
            )
            for future in (first, second):
                response = future.result()
                assert response.status_code == 200
                assert response.json() == {"accepted": True}

        conflicting = {**payload, "temperature_celsius": -3.25}
        assert (
            client.post(endpoint, json=conflicting, headers=headers).status_code == 409
        )
        unknown_time = {
            **payload,
            "reading_id": "boot-1-reading-2",
            "measured_at": None,
        }
        assert (
            client.post(endpoint, json=unknown_time, headers=headers).status_code == 200
        )

        with connect(dsn) as conn:
            rows = conn.execute(
                """
                SELECT reading_id, temperature_celsius, measured_at, received_at
                FROM sensor_readings ORDER BY reading_id
                """
            ).fetchall()
        assert [row[:3] for row in rows] == [
            ("boot-1-reading-1", -2.5, datetime(2026, 1, 1, 14, tzinfo=UTC)),
            ("boot-1-reading-2", -2.5, None),
        ]
        assert all(row[3].tzinfo is not None for row in rows)
        subprocess.run(
            [sys.executable, "-m", "doghouse.devices", "revoke", "synthetic-device"],
            check=True,
            capture_output=True,
        )
        assert client.post(endpoint, json=payload, headers=headers).status_code == 401

        assert (
            "event=telemetry.stored device=synthetic-device reading_id=boot-1-reading-1"
            in caplog.text
        )
        assert (
            "event=telemetry.duplicate device=synthetic-device reading_id=boot-1-reading-1"
            in caplog.text
        )
        assert "reading_id=boot-1-reading-2 upload_delay_s=unknown" in caplog.text
        assert "reason=reading_conflict" in caplog.text
        assert token not in caplog.text
