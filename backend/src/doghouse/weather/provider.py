import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, Field, FiniteFloat, ValidationError

WeatherKind = Literal["current", "forecast"]
Timestamp = Annotated[int, Field(ge=0, le=253402300799)]


class ProviderError(Exception):
    """Provider failure with safe context for the worker log."""


class RetryableWeatherError(ProviderError):
    """Temporary provider failure or an active cooldown."""

    def __init__(self, message: str, retry_at: datetime | None = None) -> None:
        super().__init__(message)
        self.retry_at = retry_at


class Conditions(BaseModel):
    id: int
    main: str
    description: str


class Measurements(BaseModel):
    temp: FiniteFloat
    feels_like: FiniteFloat
    humidity: int = Field(ge=0, le=100)
    pressure: FiniteFloat


class Wind(BaseModel):
    speed: FiniteFloat
    deg: int | None = None
    gust: FiniteFloat | None = None


class Clouds(BaseModel):
    all: int = Field(ge=0, le=100)


class Precipitation(BaseModel):
    one_hour: FiniteFloat | None = Field(default=None, alias="1h")
    three_hours: FiniteFloat | None = Field(default=None, alias="3h")


class WeatherPoint(BaseModel):
    dt: Timestamp
    main: Measurements
    wind: Wind | None = None
    clouds: Clouds | None = None
    rain: Precipitation | None = None
    snow: Precipitation | None = None
    weather: list[Conditions] = Field(default_factory=list)

    @property
    def valid_at(self) -> datetime:
        return datetime.fromtimestamp(self.dt, UTC)


class Forecast(BaseModel):
    points: list[WeatherPoint] = Field(alias="list", min_length=1, max_length=40)


def retry_after(value: str | None, now: datetime) -> datetime | None:
    if not value:
        return None
    try:
        if value.isascii() and value.isdecimal():
            return now + timedelta(seconds=int(value))
        deadline = parsedate_to_datetime(value)
        return (
            deadline.astimezone(UTC)
            if deadline.tzinfo
            else deadline.replace(tzinfo=UTC)
        )
    except ValueError, TypeError, OverflowError:
        return None


async def fetch_weather(
    client: httpx.AsyncClient,
    kind: WeatherKind,
    api_key: str,
    latitude: float,
    longitude: float,
) -> list[WeatherPoint]:
    endpoint = "weather" if kind == "current" else "forecast"
    try:
        async with asyncio.timeout(12):
            response = await client.get(
                f"https://api.openweathermap.org/data/2.5/{endpoint}",
                params={
                    "lat": latitude,
                    "lon": longitude,
                    "appid": api_key,
                    "units": "metric",
                },
            )
    except httpx.RequestError, TimeoutError:
        raise RetryableWeatherError("OpenWeather transport failure") from None

    status = response.status_code
    if status in (408, 429) or 500 <= status < 600:
        now = datetime.now(UTC)
        deadline = retry_after(response.headers.get("Retry-After"), now)
        if status == 429 and (deadline is None or deadline <= now):
            deadline = now + timedelta(seconds=60)
        raise RetryableWeatherError(f"OpenWeather HTTP {status}", retry_at=deadline)
    if status != 200:
        raise ProviderError(f"OpenWeather HTTP {status}")

    try:
        points = (
            [WeatherPoint.model_validate_json(response.content)]
            if kind == "current"
            else Forecast.model_validate_json(response.content).points
        )
    except ValidationError:
        raise ProviderError("OpenWeather returned an invalid payload") from None
    if len({point.dt for point in points}) != len(points):
        raise ProviderError("OpenWeather returned duplicate validity times")
    return points
