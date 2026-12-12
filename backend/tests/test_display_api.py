from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from starlette.datastructures import State

from doghouse import display_api
from doghouse.dashboard_server import app
from doghouse.database.dashboard import IndoorReading

TOKEN = "a" * 64
URL = "/api/v1/display/doghouse-01"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def client(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[AsyncClient]:
    monkeypatch.setattr(
        app,
        "state",
        State(
            {"display_device_id": "doghouse-01", "display_read_token": SecretStr(TOKEN)}
        ),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


@pytest.mark.anyio
async def test_display_requires_its_scoped_token(
    client: AsyncClient,
) -> None:
    assert (await client.get(URL)).status_code == 401
    assert (
        await client.get(URL, headers={"Authorization": "Bearer wrong"})
    ).status_code == 401
    assert (
        await client.get("/api/v1/display/other", headers=HEADERS)
    ).status_code == 404
    app.state.display_read_token = None
    assert (await client.get(URL, headers=HEADERS)).status_code == 404


@pytest.mark.parametrize("reading_kind", ["measured", "uncertain", "missing"])
@pytest.mark.anyio
async def test_display_reading_contract(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reading_kind: str
) -> None:
    moment = datetime(2026, 12, 12, 23, 30, tzinfo=UTC)
    measured = moment if reading_kind == "measured" else None
    reading = (
        None if reading_kind == "missing" else IndoorReading(20, 58, measured, moment)
    )
    connection = object()

    class Pool:
        @asynccontextmanager
        async def connection(self) -> AsyncGenerator[object]:
            yield connection

    async def read_current_indoor(
        conn: object, device_id: str, end: datetime
    ) -> tuple[IndoorReading | None, datetime | None]:
        assert conn is connection
        assert device_id == "doghouse-01"
        assert end.tzinfo == UTC
        return reading, moment if reading else None

    app.state.pool = Pool()
    monkeypatch.setattr(display_api, "read_current_indoor", read_current_indoor)
    response = await client.get(URL, headers=HEADERS)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "device_id": "doghouse-01",
        "temperature_f": 68.0 if reading else None,
        "humidity_percent": 58.0 if reading else None,
        "measured_at_unix": int(moment.timestamp()) if measured else None,
    }
