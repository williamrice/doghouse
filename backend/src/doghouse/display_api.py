from datetime import UTC, datetime
from hmac import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import Error
from psycopg_pool import AsyncConnectionPool, PoolTimeout, TooManyRequests
from pydantic import BaseModel, SecretStr

from doghouse.dashboard import fahrenheit
from doghouse.database.dashboard import read_current_indoor
from doghouse.telemetry import Identifier

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


class DisplayReading(BaseModel):
    device_id: Identifier
    temperature_f: float | None = None
    humidity_percent: float | None = None
    measured_at_unix: int | None = None


@router.get("/api/v1/display/{device_id}")
async def current_reading(
    device_id: Identifier,
    request: Request,
    response: Response,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> DisplayReading:
    """Return the selected sensor's latest reading for the physical display."""
    token: SecretStr | None = request.app.state.display_read_token
    if token is None:
        raise HTTPException(status_code=404, detail="Display endpoint disabled")
    if credentials is None or not compare_digest(
        credentials.credentials.encode(), token.get_secret_value().encode()
    ):
        raise HTTPException(
            status_code=401,
            detail="Display authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if device_id != request.app.state.display_device_id:
        raise HTTPException(status_code=404, detail="Display device not found")

    pool: AsyncConnectionPool = request.app.state.pool
    try:
        async with pool.connection() as conn:
            reading, _ = await read_current_indoor(conn, device_id, datetime.now(UTC))
    except Error, PoolTimeout, TooManyRequests:
        raise HTTPException(status_code=503, detail="Readings unavailable") from None

    response.headers["Cache-Control"] = "no-store"
    if reading is None:
        return DisplayReading(device_id=device_id)
    return DisplayReading(
        device_id=device_id,
        temperature_f=fahrenheit(reading.temperature),
        humidity_percent=reading.humidity,
        measured_at_unix=int(reading.measured_at.timestamp())
        if reading.measured_at
        else None,
    )
