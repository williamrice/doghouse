from dataclasses import dataclass
from datetime import datetime

from psycopg import AsyncConnection
from psycopg.rows import class_row
from psycopg_pool import AsyncConnectionPool


@dataclass(frozen=True)
class IndoorReading:
    temperature: float
    humidity: float
    measured_at: datetime | None
    received_at: datetime


@dataclass(frozen=True)
class WeatherReading:
    temperature: float
    humidity: int
    observed_at: datetime
    conditions: str | None


@dataclass(frozen=True)
class HistoryBucket:
    series: str
    bucket: datetime
    temperature: float | None
    humidity: float | None
    minimum: float | None
    maximum: float | None
    period_minimum: float | None
    period_maximum: float | None
    period_average: float | None


@dataclass(frozen=True)
class DashboardReadings:
    devices: list[str]
    selected_device: str | None
    indoor: IndoorReading | None
    last_seen: datetime | None
    outdoor: WeatherReading | None
    history: list[HistoryBucket]


HISTORY_QUERY = """
    WITH bounds AS (
        SELECT %(start)s::timestamptz AS starts, %(end)s::timestamptz AS ends,
               make_interval(secs => %(seconds)s) AS stride,
               '2000-01-01 00:00:00+00'::timestamptz AS origin
    ),
    weather AS (
        SELECT DISTINCT ON (valid_at) valid_at, temperature_celsius, humidity_percent
        FROM weather_points, bounds
        WHERE kind = 'current' AND valid_at >= starts AND valid_at <= ends
        ORDER BY valid_at, scheduled_at DESC
    ),
    points AS (
        SELECT 'indoor' AS series, measured_at AS observed_at,
               temperature_celsius, humidity_percent
        FROM sensor_readings, bounds
        WHERE device_id = %(device)s AND measured_at >= starts AND measured_at <= ends
        UNION ALL
        SELECT 'outdoor', valid_at, temperature_celsius, humidity_percent FROM weather
    ),
    grouped AS (
        SELECT series, date_bin(stride, observed_at, origin) AS bucket,
               avg(temperature_celsius) AS temperature, avg(humidity_percent) AS humidity,
               min(temperature_celsius) AS minimum, max(temperature_celsius) AS maximum,
               sum(temperature_celsius) AS total, count(*) AS samples
        FROM points, bounds
        GROUP BY 1, 2
    )
    SELECT series.series, timeline.bucket, grouped.temperature, grouped.humidity,
           grouped.minimum, grouped.maximum,
           min(grouped.minimum) OVER period AS period_minimum,
           max(grouped.maximum) OVER period AS period_maximum,
           sum(grouped.total) OVER period / nullif(sum(grouped.samples) OVER period, 0)
               AS period_average
    FROM bounds
    CROSS JOIN generate_series(
        date_bin(stride, starts, origin), date_bin(stride, ends, origin), stride
    ) AS timeline(bucket)
    CROSS JOIN (VALUES ('indoor'), ('outdoor')) AS series(series)
    LEFT JOIN grouped ON grouped.series = series.series AND grouped.bucket = timeline.bucket
    WINDOW period AS (PARTITION BY series.series)
    ORDER BY timeline.bucket, series.series
"""


async def read_current_indoor(
    conn: AsyncConnection, device_id: str | None, end: datetime
) -> tuple[IndoorReading | None, datetime | None]:
    """Read the latest usable sample and most recent receipt for this exact device."""
    async with conn.cursor(row_factory=class_row(IndoorReading)) as indoor_cursor:
        await indoor_cursor.execute(
            """
            SELECT temperature_celsius AS temperature, humidity_percent AS humidity,
                   measured_at, received_at
            FROM sensor_readings WHERE device_id = %s
            ORDER BY received_at DESC LIMIT 1
            """,
            (device_id,),
        )
        last_received = await indoor_cursor.fetchone()
        await indoor_cursor.execute(
            """
            SELECT temperature_celsius AS temperature, humidity_percent AS humidity,
                   measured_at, received_at
            FROM sensor_readings WHERE device_id = %s AND measured_at <= %s
            ORDER BY measured_at DESC LIMIT 1
            """,
            (device_id, end),
        )
        indoor = await indoor_cursor.fetchone()
        if indoor is None and last_received and last_received.measured_at is None:
            indoor = last_received
    return indoor, last_received.received_at if last_received else None


async def read_dashboard(
    pool: AsyncConnectionPool,
    device_id: str | None,
    end: datetime,
    *,
    start: datetime | None = None,
    bucket_seconds: int = 1800,
) -> DashboardReadings:
    """Fetch bounded dashboard data. Unknown measurement times stay out of history."""
    async with pool.connection() as conn:
        cursor = await conn.execute(
            """
            SELECT device_id FROM devices
            ORDER BY (device_id IS DISTINCT FROM %s), device_id LIMIT 100
            """,
            (device_id,),
        )
        devices = [row[0] for row in await cursor.fetchall()]
        selected = device_id if device_id in devices else next(iter(devices), None)

        indoor, last_seen = await read_current_indoor(conn, selected, end)

        async with conn.cursor(row_factory=class_row(WeatherReading)) as weather_cursor:
            await weather_cursor.execute(
                """
                SELECT temperature_celsius AS temperature, humidity_percent AS humidity,
                       valid_at AS observed_at, details #>> '{weather,0,description}' AS conditions
                FROM weather_points WHERE kind = 'current' AND valid_at <= %s
                ORDER BY valid_at DESC, scheduled_at DESC LIMIT 1
                """,
                (end,),
            )
            outdoor = await weather_cursor.fetchone()

        history: list[HistoryBucket] = []
        if start is not None:
            async with conn.cursor(
                row_factory=class_row(HistoryBucket)
            ) as history_cursor:
                await history_cursor.execute(
                    HISTORY_QUERY,
                    {
                        "device": selected,
                        "start": start,
                        "end": end,
                        "seconds": bucket_seconds,
                    },
                )
                history = await history_cursor.fetchall()

    return DashboardReadings(
        devices,
        selected,
        indoor,
        last_seen,
        outdoor,
        history,
    )
