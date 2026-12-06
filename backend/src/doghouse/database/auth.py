from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from psycopg.rows import class_row
from psycopg_pool import AsyncConnectionPool


@dataclass(frozen=True)
class Credentials:
    account_id: UUID
    password_hash: str


async def reserve_login(pool: AsyncConnectionPool, client_key: bytes) -> bool:
    async with pool.connection() as conn:
        result = await conn.execute(
            """
            INSERT INTO dashboard_login_attempts (client_key, window_started, attempts)
            VALUES (%s, now(), 1)
            ON CONFLICT (client_key) DO UPDATE
            SET window_started = CASE WHEN dashboard_login_attempts.window_started
                <= now() - interval '15 minutes' THEN now()
                ELSE dashboard_login_attempts.window_started END,
                attempts = CASE WHEN dashboard_login_attempts.window_started
                <= now() - interval '15 minutes' THEN 1
                ELSE dashboard_login_attempts.attempts + 1 END
            WHERE dashboard_login_attempts.window_started <= now() - interval '15 minutes'
               OR dashboard_login_attempts.attempts < 10
            RETURNING attempts
            """,
            (client_key,),
        )
        return await result.fetchone() is not None


async def find_account(pool: AsyncConnectionPool, username: str) -> Credentials | None:
    async with (
        pool.connection() as conn,
        conn.cursor(row_factory=class_row(Credentials)) as cursor,
    ):
        await cursor.execute(
            "SELECT account_id, password_hash FROM dashboard_accounts WHERE username = %s",
            (username,),
        )
        return await cursor.fetchone()


async def save_session(
    pool: AsyncConnectionPool, session_id: UUID, account_id: UUID, expires: datetime
) -> None:
    async with pool.connection() as conn:
        await conn.execute("DELETE FROM dashboard_sessions WHERE expires_at <= now()")
        await conn.execute("""
            DELETE FROM dashboard_login_attempts
            WHERE window_started < now() - interval '1 day'
            """)
        await conn.execute(
            "INSERT INTO dashboard_sessions (session_id, account_id, expires_at) VALUES (%s, %s, %s)",
            (session_id, account_id, expires),
        )


async def session_active(
    pool: AsyncConnectionPool, session_id: UUID, account_id: UUID
) -> bool:
    async with pool.connection() as conn:
        result = await conn.execute(
            """
            SELECT 1 FROM dashboard_sessions
            WHERE session_id = %s AND account_id = %s AND expires_at > now()
            """,
            (session_id, account_id),
        )
        return await result.fetchone() is not None


async def revoke_session(pool: AsyncConnectionPool, session_id: UUID) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            "DELETE FROM dashboard_sessions WHERE session_id = %s", (session_id,)
        )
