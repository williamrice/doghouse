from datetime import UTC, datetime
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, field_validator

Identifier = Annotated[
    str, Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
]

Label = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[^\x00]+$")]


class TelemetryReading(BaseModel):
    """Firmware telemetry payload with optional measurement and device metadata."""

    device_id: Identifier
    reading_id: Identifier
    sensor_model: Label
    measured_at: AwareDatetime | None = None
    temperature_celsius: float = Field(ge=-40, le=125)
    humidity_percent: float = Field(ge=0, le=100)
    wifi_rssi_dbm: int | None = Field(default=None, ge=-127, le=0)
    uptime_seconds: int | None = Field(default=None, ge=0, le=2**63 - 1)
    firmware_version: Label | None = None

    @field_validator("measured_at")
    @classmethod
    def normalize_measurement_time(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        try:
            return value.astimezone(UTC)
        except OverflowError as exc:
            raise ValueError(
                "Measurement time is outside the supported UTC range"
            ) from exc
