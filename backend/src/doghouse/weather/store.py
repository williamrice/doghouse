from datetime import datetime

from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from doghouse.weather.provider import (
    ProviderError,
    RetryableWeatherError,
    WeatherKind,
    WeatherPoint,
)


async def reserve_request(pool: AsyncConnectionPool, limit: int) -> None:
    """Charge an attempt before contacting the provider, across worker processes."""
    async with pool.connection() as conn:
        cursor = await conn.execute(
            """
            INSERT INTO weather_request_budget (singleton, utc_day, calls)
            VALUES (true, (now() AT TIME ZONE 'UTC')::date, 1)
            ON CONFLICT (singleton) DO UPDATE
            SET calls = CASE WHEN weather_request_budget.utc_day = EXCLUDED.utc_day
                             THEN weather_request_budget.calls + 1 ELSE 1 END,
                utc_day = EXCLUDED.utc_day
            WHERE (weather_request_budget.utc_day < EXCLUDED.utc_day
                   OR weather_request_budget.calls < %s)
              AND (weather_request_budget.retry_after IS NULL
                   OR weather_request_budget.retry_after <= now())
            RETURNING calls
            """,
            (limit,),
        )
        if await cursor.fetchone() is not None:
            return
        cursor = await conn.execute(
            "SELECT retry_after FROM weather_request_budget WHERE retry_after > now()"
        )
        cooldown = await cursor.fetchone()
        if cooldown:
            raise RetryableWeatherError(
                "OpenWeather cooldown active", retry_at=cooldown[0]
            )
        raise ProviderError("OpenWeather daily request budget exhausted")


async def record_cooldown(pool: AsyncConnectionPool, retry_at: datetime) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            "UPDATE weather_request_budget SET retry_after = greatest(retry_after, %s)",
            (retry_at,),
        )


async def already_collected(
    pool: AsyncConnectionPool, kind: WeatherKind, scheduled_at: datetime
) -> bool:
    async with pool.connection() as conn:
        cursor = await conn.execute(
            "SELECT 1 FROM weather_collections WHERE kind = %s AND scheduled_at = %s",
            (kind, scheduled_at),
        )
        return await cursor.fetchone() is not None


async def save_collection(
    pool: AsyncConnectionPool,
    kind: WeatherKind,
    scheduled_at: datetime,
    retrieved_at: datetime,
    points: list[WeatherPoint],
) -> None:
    """Commit a complete collection; replay of the same slot leaves it unchanged."""
    async with pool.connection() as conn:
        cursor = await conn.execute(
            """
            INSERT INTO weather_collections (kind, scheduled_at, retrieved_at)
            VALUES (%s, %s, %s) ON CONFLICT DO NOTHING RETURNING kind
            """,
            (kind, scheduled_at, retrieved_at),
        )
        if await cursor.fetchone() is None:
            return
        await cursor.executemany(
            """
            INSERT INTO weather_points (
                kind, scheduled_at, valid_at, temperature_celsius, humidity_percent, details
            ) VALUES (%s, %s, %s, %s, %s, %s)
            """,
            [
                (
                    kind,
                    scheduled_at,
                    point.valid_at,
                    point.main.temp,
                    point.main.humidity,
                    Jsonb(point.model_dump(mode="json", exclude={"dt"})),
                )
                for point in points
            ],
        )
