import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hmac import compare_digest, digest
from secrets import token_urlsafe
from typing import Annotated
from urllib.parse import parse_qs
from uuid import UUID, uuid4

import jwt
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from psycopg import Error
from psycopg_pool import AsyncConnectionPool, PoolTimeout, TooManyRequests

from doghouse.accounts import USERNAME, passwords
from doghouse.config import MAX_PASSWORD_LENGTH
from doghouse.database.auth import (
    find_account,
    reserve_login,
    revoke_session,
    save_session,
    session_active,
)
from doghouse.web_templates import templates

router = APIRouter()
JWT_ISSUER = "doghouse"
JWT_AUDIENCE = "doghouse-dashboard"
SESSION_AGE = timedelta(hours=24)
LOGIN_CSRF_AGE = 900
MAX_FORM_BYTES = 4096
NO_STORE = {"Cache-Control": "no-store"}
DATABASE_ERRORS = (Error, PoolTimeout, TooManyRequests)


class SignInRequired(Exception):
    """The dashboard request has no active browser session."""


@dataclass(frozen=True)
class Session:
    session_id: UUID
    account_id: UUID
    csrf: str


@dataclass(frozen=True)
class DashboardAuth:
    secret: bytes
    secure: bool
    dummy_hash: str
    password_slots: asyncio.Semaphore

    @property
    def session_cookie(self) -> str:
        return self.cookie_name("doghouse-session")

    @property
    def login_cookie(self) -> str:
        return self.cookie_name("doghouse-login")

    def cookie_name(self, name: str) -> str:
        return f"__Host-{name}" if self.secure else name


async def configure_auth(secret: str | None, secure: bool) -> DashboardAuth | None:
    if secret is None:
        return None
    dummy_hash = await asyncio.to_thread(passwords.hash, token_urlsafe(32))
    return DashboardAuth(secret.encode(), secure, dummy_hash, asyncio.Semaphore(2))


def auth_settings(request: Request) -> DashboardAuth:
    settings: DashboardAuth | None = request.app.state.dashboard_auth
    if settings is None:
        raise HTTPException(
            status_code=503, detail="Dashboard sign-in is not configured"
        )
    return settings


def decode_session(token: str, auth: DashboardAuth) -> Session:
    try:
        claims = jwt.decode(
            token,
            auth.secret,
            algorithms=["HS256"],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={
                "require": ["iss", "aud", "sub", "jti", "iat", "exp", "csrf"],
                "strict_aud": True,
            },
        )
        csrf = claims["csrf"]
        if not isinstance(csrf, str):
            raise TypeError("Invalid CSRF claim")
        return Session(UUID(claims["jti"]), UUID(claims["sub"]), csrf)
    except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
        raise SignInRequired from exc


async def require_session(request: Request) -> Session:
    auth = auth_settings(request)
    token = request.cookies.get(auth.session_cookie)
    if not token or len(token) > 2048:
        raise SignInRequired
    session = decode_session(token, auth)
    pool: AsyncConnectionPool = request.app.state.pool
    try:
        if not await session_active(pool, session.session_id, session.account_id):
            raise SignInRequired
    except DATABASE_ERRORS:
        raise HTTPException(
            status_code=503, detail="Sign-in is temporarily unavailable"
        ) from None
    return session


async def sign_in_required(request: Request, _exc: Exception) -> Response:
    url = request.url_for("login").path
    if request.headers.get("HX-Request") == "true":
        return Response(status_code=401, headers={**NO_STORE, "HX-Redirect": url})
    return RedirectResponse(url, status_code=303, headers=NO_STORE)


async def bounded_form(request: Request) -> dict[str, str]:
    content_type = (
        request.headers.get("Content-Type", "").partition(";")[0].strip().lower()
    )
    if content_type != "application/x-www-form-urlencoded":
        raise HTTPException(status_code=415, detail="Expected a form submission")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_FORM_BYTES:
            raise HTTPException(status_code=413, detail="Form is too large")
        body.extend(chunk)
    try:
        fields = parse_qs(
            body.decode(),
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=3,
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid form submission") from None
    if any(len(values) != 1 for values in fields.values()):
        raise HTTPException(status_code=400, detail="Invalid form submission")
    return {key: values[0] for key, values in fields.items()}


def render_login(
    request: Request,
    auth: DashboardAuth,
    message: str | None = None,
    status: int = 200,
) -> HTMLResponse:
    csrf = token_urlsafe(24)
    response = templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"csrf": csrf, "error": message},
        status_code=status,
        headers=NO_STORE,
    )
    response.set_cookie(
        auth.login_cookie,
        csrf,
        httponly=True,
        secure=auth.secure,
        samesite="strict",
        max_age=LOGIN_CSRF_AGE,
    )
    if status == 429:
        response.headers["Retry-After"] = "900"
    return response


@router.get(
    "/login", response_class=HTMLResponse, include_in_schema=False, name="login"
)
async def login_page(request: Request) -> HTMLResponse:
    return render_login(request, auth_settings(request))


def password_matches(password_hash: str, candidate: str) -> bool:
    try:
        return passwords.verify(password_hash, candidate)
    except VerificationError, InvalidHashError:
        return False


@router.post("/login", include_in_schema=False, name="submit-login")
async def login(request: Request) -> Response:
    auth = auth_settings(request)
    form = await bounded_form(request)
    csrf = request.cookies.get(auth.login_cookie)
    if not csrf or not compare_digest(csrf.encode(), form.get("csrf", "").encode()):
        return render_login(request, auth, "The sign-in form expired. Try again.", 403)

    pool: AsyncConnectionPool = request.app.state.pool
    client = request.client.host if request.client else "unknown"
    client_key = digest(auth.secret, client.encode(), "sha256")
    username = form.get("username", "").strip().lower()
    candidate = form.get("password", "")
    try:
        if not await reserve_login(pool, client_key):
            return render_login(
                request,
                auth,
                "Too many sign-in attempts. Try again in 15 minutes.",
                429,
            )
        account = (
            await find_account(pool, username) if USERNAME.fullmatch(username) else None
        )
        if not candidate or len(candidate) > MAX_PASSWORD_LENGTH:
            return render_login(
                request, auth, "Username or password is incorrect.", 401
            )
        async with auth.password_slots:
            matches = await asyncio.to_thread(
                password_matches,
                account.password_hash if account else auth.dummy_hash,
                candidate,
            )
        if not matches or account is None:
            return render_login(
                request, auth, "Username or password is incorrect.", 401
            )

        session_id = uuid4()
        issued = datetime.now(UTC)
        expires = issued + SESSION_AGE
        token = jwt.encode(
            {
                "iss": JWT_ISSUER,
                "aud": JWT_AUDIENCE,
                "sub": str(account.account_id),
                "jti": str(session_id),
                "iat": issued,
                "exp": expires,
                "csrf": token_urlsafe(24),
            },
            auth.secret,
            algorithm="HS256",
        )
        await save_session(pool, session_id, account.account_id, expires)
    except DATABASE_ERRORS:
        return render_login(request, auth, "Sign-in is temporarily unavailable.", 503)

    response = RedirectResponse(
        request.url_for("dashboard").path, status_code=303, headers=NO_STORE
    )
    response.set_cookie(
        auth.session_cookie,
        token,
        httponly=True,
        secure=auth.secure,
        samesite="lax",
        max_age=int(SESSION_AGE.total_seconds()),
    )
    response.delete_cookie(
        auth.login_cookie, secure=auth.secure, httponly=True, samesite="strict"
    )
    return response


@router.post("/logout", include_in_schema=False, name="logout")
async def logout(
    request: Request, session: Annotated[Session, Depends(require_session)]
) -> Response:
    auth = auth_settings(request)
    form = await bounded_form(request)
    if not compare_digest(session.csrf.encode(), form.get("csrf", "").encode()):
        raise HTTPException(status_code=403, detail="Invalid sign-out request")
    pool: AsyncConnectionPool = request.app.state.pool
    try:
        await revoke_session(pool, session.session_id)
    except DATABASE_ERRORS:
        raise HTTPException(
            status_code=503, detail="Sign-out is temporarily unavailable"
        ) from None
    response = RedirectResponse(
        request.url_for("login").path, status_code=303, headers=NO_STORE
    )
    response.delete_cookie(
        auth.session_cookie, secure=auth.secure, httponly=True, samesite="lax"
    )
    return response
