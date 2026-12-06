from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from psycopg import Error
from psycopg_pool import AsyncConnectionPool, PoolTimeout, TooManyRequests

from doghouse.auth import Session, SignInRequired, require_session, sign_in_required
from doghouse.auth import router as auth_router
from doghouse.database.dashboard import DashboardReadings, HistoryBucket, read_dashboard
from doghouse.telemetry import Identifier
from doghouse.web_templates import FRONTEND, templates

router = APIRouter()
INDOOR_FRESHNESS = timedelta(minutes=5)
OUTDOOR_FRESHNESS = timedelta(minutes=30)
COMPARISON_TOLERANCE = timedelta(minutes=15)


@dataclass(frozen=True)
class Period:
    label: str
    days: int
    bucket_minutes: int

    @property
    def interval_label(self) -> str:
        if self.bucket_minutes < 60:
            return f"{self.bucket_minutes} min"
        return f"{self.bucket_minutes // 60} hr"


PERIODS = {
    "day": Period("24 hours", 1, 30),
    "week": Period("7 days", 7, 180),
    "month": Period("30 days", 30, 720),
}


def fahrenheit(celsius: float | None) -> float | None:
    return None if celsius is None else round(celsius * 1.8 + 32, 1)


def age_label(moment: datetime | None, now: datetime) -> str:
    if moment is None:
        return "No data"
    minutes = max(0, int((now - moment).total_seconds() // 60))
    if minutes < 1:
        return "Just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 1440:
        return f"{minutes // 60} hr ago"
    return f"{minutes // 1440} d ago"


def dashboard_url(period: str, device: str | None) -> str:
    params = {"period": period}
    if device is not None:
        params["device"] = device
    return "?" + urlencode(params)


def chart_series(rows: list[HistoryBucket]) -> dict[str, list[float | None]]:
    return {
        "temperature": [fahrenheit(row.temperature) for row in rows],
        "minimum": [fahrenheit(row.minimum) for row in rows],
        "maximum": [fahrenheit(row.maximum) for row in rows],
        "humidity": [
            None if row.humidity is None else round(row.humidity, 1) for row in rows
        ],
    }


def view_data(
    readings: DashboardReadings, period: Period, now: datetime, timezone: ZoneInfo
) -> dict[str, object]:
    indoor = readings.indoor
    outdoor = readings.outdoor
    measured_at = indoor.measured_at if indoor else None
    indoor_fresh = measured_at is not None and now - measured_at <= INDOOR_FRESHNESS
    outdoor_fresh = (
        outdoor is not None and now - outdoor.observed_at <= OUTDOOR_FRESHNESS
    )
    difference = None
    if (
        indoor
        and outdoor
        and measured_at
        and indoor_fresh
        and outdoor_fresh
        and abs(measured_at - outdoor.observed_at) <= COMPARISON_TOLERANCE
    ):
        difference = round((indoor.temperature - outdoor.temperature) * 1.8, 1)

    indoor_rows = [row for row in readings.history if row.series == "indoor"]
    outdoor_rows = [row for row in readings.history if row.series == "outdoor"]
    chart = {
        "labels": [
            row.bucket.astimezone(timezone).strftime("%b %d, %I:%M %p %Z")
            for row in indoor_rows
        ],
        "shortLabels": [
            row.bucket.astimezone(timezone).strftime(
                "%I:%M %p" if period.days == 1 else "%b %d"
            )
            for row in indoor_rows
        ],
        "indoor": chart_series(indoor_rows),
        "outdoor": chart_series(outdoor_rows),
    }
    stats = {
        label: [
            fahrenheit(rows[0].period_minimum),
            fahrenheit(rows[0].period_average),
            fahrenheit(rows[0].period_maximum),
        ]
        for label, rows in (("Indoor", indoor_rows), ("Outdoor", outdoor_rows))
        if rows
    }
    return {
        "indoor_temp": fahrenheit(indoor.temperature) if indoor else None,
        "outdoor_temp": fahrenheit(outdoor.temperature) if outdoor else None,
        "indoor_humidity": round(indoor.humidity, 1) if indoor else None,
        "outdoor_humidity": outdoor.humidity if outdoor else None,
        "conditions": outdoor.conditions.capitalize()
        if outdoor and outdoor.conditions
        else None,
        "indoor_age": age_label(measured_at, now)
        if measured_at
        else "Time unknown"
        if indoor
        else "No readings yet",
        "outdoor_age": age_label(outdoor.observed_at if outdoor else None, now),
        "indoor_fresh": indoor_fresh,
        "outdoor_fresh": outdoor_fresh,
        "last_seen": readings.last_seen.astimezone(timezone)
        if readings.last_seen
        else None,
        "online": readings.last_seen is not None
        and now - readings.last_seen <= INDOOR_FRESHNESS,
        "difference": difference,
        "chart": chart,
        "stats": stats,
    }


@router.get("/", response_class=HTMLResponse, include_in_schema=False, name="dashboard")
async def dashboard(
    request: Request,
    session: Annotated[Session, Depends(require_session)],
    period: Annotated[str, Query(pattern="^(day|week|month)$")] = "day",
    device: Identifier | None = None,
) -> HTMLResponse:
    pool: AsyncConnectionPool = request.app.state.pool
    timezone: ZoneInfo = request.app.state.display_timezone
    selected_period = PERIODS[period]
    now = datetime.now(UTC)
    try:
        readings = await read_dashboard(
            pool,
            device,
            now,
            start=now - timedelta(days=selected_period.days),
            bucket_seconds=selected_period.bucket_minutes * 60,
        )
    except Error, PoolTimeout, TooManyRequests:
        return templates.TemplateResponse(
            request=request,
            name="dashboard.html",
            context={"unavailable": True, "sign_out_csrf": session.csrf},
            status_code=503,
            headers={"Cache-Control": "no-store"},
        )

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "view": view_data(readings, selected_period, now, timezone),
            "sign_out_csrf": session.csrf,
            "devices": readings.devices,
            "device": readings.selected_device,
            "period": period,
            "periods": PERIODS,
            "selected_period": selected_period,
            "dashboard_url": dashboard_url,
        },
        headers={"Cache-Control": "no-store"},
    )


@router.get(
    "/dashboard/conditions",
    dependencies=[Depends(require_session)],
    response_class=HTMLResponse,
    include_in_schema=False,
    name="dashboard-conditions",
)
async def conditions(
    request: Request, device: Identifier | None = None
) -> HTMLResponse:
    pool: AsyncConnectionPool = request.app.state.pool
    timezone: ZoneInfo = request.app.state.display_timezone
    now = datetime.now(UTC)
    try:
        readings = await read_dashboard(pool, device, now)
    except Error, PoolTimeout, TooManyRequests:
        raise HTTPException(status_code=503, detail="Readings unavailable") from None

    return templates.TemplateResponse(
        request=request,
        name="conditions.html",
        context={
            "view": view_data(readings, PERIODS["day"], now, timezone),
            "device": readings.selected_device,
        },
        headers={"Cache-Control": "no-store"},
    )


def install_dashboard(app: FastAPI) -> None:
    app.mount(
        "/static",
        StaticFiles(directory=FRONTEND / "static", check_dir=False),
        name="dashboard-static",
    )
    app.include_router(router)
    app.include_router(auth_router)
    app.add_exception_handler(SignInRequired, sign_in_required)
