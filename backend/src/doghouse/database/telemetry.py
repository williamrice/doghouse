from datetime import datetime
from hashlib import sha256
from hmac import compare_digest
from typing import Literal

from psycopg import AsyncConnection, IsolationLevel
from psycopg_pool import AsyncConnectionPool

from doghouse.telemetry import TelemetryReading


class UnauthorizedDevice(Exception):
    """The credential does not authorize ingestion for this device."""


class ReadingConflict(Exception):
    """An existing reading ID was submitted with a different payload."""


def token_digest(token: str) -> bytes:
    """Hash an opaque, randomly generated device token for storage or comparison."""
    return sha256(token.encode("utf-8")).digest()


async def configure_connection(conn: AsyncConnection) -> None:
    """Require a fresh snapshot per statement and a durable commit for ingest."""
    await conn.set_isolation_level(IsolationLevel.READ_COMMITTED)
    await conn.execute("SET synchronous_commit = on")
    await conn.execute("SET TIME ZONE 'UTC'")
    await conn.commit()


async def store_reading(
    pool: AsyncConnectionPool,
    reading: TelemetryReading,
    token: str,
    received_at: datetime,
) -> Literal["stored", "duplicate"]:
    """Commit a new reading or identify an identical replay in one transaction."""
    values = (
        reading.sensor_model,
        reading.measured_at,
        reading.temperature_celsius,
        reading.humidity_percent,
        reading.wifi_rssi_dbm,
        reading.uptime_seconds,
        reading.firmware_version,
    )
    key = (reading.device_id, reading.reading_id)
    digest = token_digest(token)

    async with pool.connection() as conn:
        # Hold the device row stable through commit so revocation and ingestion serialize.
        cursor = await conn.execute(
            "SELECT token_digest FROM devices WHERE device_id = %s FOR SHARE",
            (reading.device_id,),
        )
        device = await cursor.fetchone()
        if not device or device[0] is None or not compare_digest(device[0], digest):
            raise UnauthorizedDevice

        cursor = await conn.execute(
            """
            INSERT INTO sensor_readings (
                device_id, reading_id, sensor_model, measured_at, temperature_celsius,
                humidity_percent, wifi_rssi_dbm, uptime_seconds, firmware_version,
                received_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (device_id, reading_id) DO NOTHING
            RETURNING reading_id
            """,
            (*key, *values, received_at),
        )
        if await cursor.fetchone() is not None:
            return "stored"

        # Under READ COMMITTED this new statement sees the winner of a concurrent insert.
        cursor = await conn.execute(
            """
            SELECT sensor_model, measured_at, temperature_celsius, humidity_percent,
                   wifi_rssi_dbm, uptime_seconds, firmware_version
            FROM sensor_readings WHERE device_id = %s AND reading_id = %s
            """,
            key,
        )
        if await cursor.fetchone() != values:
            raise ReadingConflict
        return "duplicate"
