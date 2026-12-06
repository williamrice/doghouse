from datetime import UTC, datetime

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="Doghouse Monitor")


class TelemetryReading(BaseModel):
    device_id: str
    sensor_model: str
    temperature_celsius: float = Field(ge=-40, le=125)
    humidity_percent: float = Field(ge=0, le=100)


@app.post("/api/v1/telemetry")
def receive_telemetry(reading: TelemetryReading) -> dict[str, bool]:
    fahrenheit = reading.temperature_celsius * 1.8 + 32

    print(
        f"[{datetime.now(UTC).isoformat()}] "
        f"{reading.device_id} | "
        f"Temperature: {fahrenheit:.1f} F | "
        f"Humidity: {reading.humidity_percent:.1f}%",
        flush=True,
    )

    return {"accepted": True}
