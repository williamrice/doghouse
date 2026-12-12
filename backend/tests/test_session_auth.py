import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg import connect
from psycopg.conninfo import conninfo_to_dict

from doghouse.accounts import provision_account
from doghouse.config import Settings
from doghouse.dashboard_server import app


def test_household_sign_in_and_revocation(monkeypatch: pytest.MonkeyPatch) -> None:
    dsn = os.environ.get("DOGHOUSE_TEST_DATABASE_DSN")
    if not dsn:
        pytest.skip(
            "Set DOGHOUSE_TEST_DATABASE_DSN to a disposable PostgreSQL database"
        )
    monkeypatch.setenv("DOGHOUSE_DATABASE_DSN", dsn)
    password = conninfo_to_dict(dsn).get("password")
    if password is not None:
        monkeypatch.setenv("DOGHOUSE_DATABASE_PASSWORD", str(password))
    secret = "synthetic-dashboard-test-key-0123456789"
    monkeypatch.setenv("DOGHOUSE_SESSION_SECRET", secret)
    monkeypatch.setenv("DOGHOUSE_SESSION_COOKIE_SECURE", "true")
    monkeypatch.setenv("DOGHOUSE_MIN_PASSWORD_LENGTH", "8")
    command.upgrade(
        Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "heads"
    )

    admin_password = "synthetic admin password"
    user_password = "fict1234"
    minimum = Settings().min_password_length
    assert provision_account(
        dsn, "test-admin", admin_password, admin=True, min_password_length=minimum
    )
    assert not provision_account(
        dsn, "test-admin", "different password", admin=True, min_password_length=minimum
    )
    with pytest.raises(ValueError, match="8–128 characters"):
        provision_account(
            dsn, "too-short", "1234567", admin=False, min_password_length=minimum
        )
    assert provision_account(
        dsn, "test-household", user_password, admin=False, min_password_length=minimum
    )

    cookie = "__Host-doghouse-session"
    login_cookie = "__Host-doghouse-login"
    with TestClient(
        app, base_url="https://doghouse.test", follow_redirects=False
    ) as client:
        assert client.get("/").headers["location"] == "/login"
        assert client.post("/api/v1/telemetry", json={}).status_code == 404
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/health/ready").status_code == 200
        unauthenticated = client.get(
            "/dashboard/conditions", headers={"HX-Request": "true"}
        )
        assert unauthenticated.status_code == 401
        assert unauthenticated.headers["HX-Redirect"] == "/login"
        assert (
            client.post(
                "/login", data={"username": "test-admin", "password": admin_password}
            ).status_code
            == 403
        )

        assert client.get("/login").status_code == 200
        csrf = client.cookies.get(login_cookie)
        assert csrf
        bad = client.post(
            "/login",
            data={
                "username": "test-admin",
                "password": "different password",
                "csrf": csrf,
            },
        )
        assert bad.status_code == 401
        assert "different password" not in bad.text

        csrf = client.cookies.get(login_cookie)
        assert csrf
        signed_in = client.post(
            "/login",
            data={"username": "test-admin", "password": admin_password, "csrf": csrf},
        )
        assert signed_in.status_code == 303
        assert signed_in.headers["location"] == "/"
        session_cookie = next(
            value
            for value in signed_in.headers.get_list("set-cookie")
            if value.startswith(cookie + "=")
        )
        assert all(
            attribute in session_cookie
            for attribute in ("Secure", "HttpOnly", "SameSite=lax")
        )
        assert "Max-Age=86400" in session_cookie
        token = client.cookies.get(cookie)
        assert token
        dashboard = client.get("/")
        assert dashboard.status_code == 200
        assert client.get("/dashboard/conditions").status_code == 200
        logout_csrf = re.search(r'name="csrf" value="([^"]+)"', dashboard.text)
        assert logout_csrf
        assert client.post("/logout", data={"csrf": "invalid-token"}).status_code == 403
        assert client.post("/logout", data={"csrf": logout_csrf[1]}).status_code == 303
        assert client.get("/").status_code == 303
        assert (
            client.get("/", headers={"Cookie": f"{cookie}={token}"}).status_code == 303
        )

        client.get("/login")
        csrf = client.cookies.get(login_cookie)
        assert csrf
        assert (
            client.post(
                "/login",
                data={
                    "username": "test-household",
                    "password": user_password,
                    "csrf": csrf,
                },
            ).status_code
            == 303
        )
        active_token = client.cookies.get(cookie)
        assert active_token
        claims = jwt.decode(
            active_token, secret, algorithms=["HS256"], audience="doghouse-dashboard"
        )
        assert claims["exp"] - claims["iat"] == 86400
        client.cookies.clear()
        forged = jwt.encode(
            claims, "another-synthetic-secret-0123456789", algorithm="HS256"
        )
        assert (
            client.get("/", headers={"Cookie": f"{cookie}={forged}"}).status_code == 303
        )
        claims["exp"] = datetime.now(UTC) - timedelta(seconds=1)
        expired = jwt.encode(claims, secret, algorithm="HS256")
        assert (
            client.get("/", headers={"Cookie": f"{cookie}={expired}"}).status_code
            == 303
        )

        with connect(dsn) as conn:
            conn.execute(
                "UPDATE dashboard_login_attempts SET attempts = 10, window_started = now()"
            )
        client.get("/login")
        csrf = client.cookies.get(login_cookie)
        assert csrf
        limited = client.post(
            "/login",
            data={
                "username": "test-household",
                "password": user_password,
                "csrf": csrf,
            },
        )
        assert limited.status_code == 429
        assert limited.headers["Retry-After"] == "900"
