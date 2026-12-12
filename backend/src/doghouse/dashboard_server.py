from fastapi import FastAPI, HTTPException, Request
from psycopg import Error
from psycopg_pool import AsyncConnectionPool, PoolTimeout, TooManyRequests

from doghouse.dashboard import install_dashboard
from doghouse.display_api import router as display_router
from doghouse.runtime import lifespan

app = FastAPI(
    title="Doghouse Dashboard",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
install_dashboard(app)
app.include_router(display_router)


@app.get("/health/ready")
async def readiness(request: Request) -> dict[str, str]:
    if request.app.state.dashboard_auth is None:
        raise HTTPException(
            status_code=503, detail="Dashboard sign-in is not configured"
        )

    pool: AsyncConnectionPool = request.app.state.pool
    try:
        async with pool.connection() as conn:
            result = await conn.execute(
                """
                SELECT NOT current_setting('transaction_read_only')::boolean
                    AND has_column_privilege('devices', 'device_id', 'SELECT')
                    AND has_table_privilege('dashboard_accounts', 'SELECT')
                    AND has_table_privilege('sensor_readings', 'SELECT')
                    AND has_table_privilege('weather_points', 'SELECT')
                    AND has_table_privilege('dashboard_sessions', 'SELECT')
                    AND has_table_privilege('dashboard_sessions', 'INSERT')
                    AND has_table_privilege('dashboard_sessions', 'DELETE')
                    AND has_table_privilege('dashboard_login_attempts', 'SELECT')
                    AND has_table_privilege('dashboard_login_attempts', 'INSERT')
                    AND has_table_privilege('dashboard_login_attempts', 'UPDATE')
                    AND has_table_privilege('dashboard_login_attempts', 'DELETE')
                """
            )
            if await result.fetchone() != (True,):
                raise HTTPException(
                    status_code=503, detail="Dashboard database is not ready"
                )
    except Error, PoolTimeout, TooManyRequests:
        raise HTTPException(
            status_code=503, detail="Dashboard database is not ready"
        ) from None
    return {"status": "ok"}
