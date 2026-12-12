from pathlib import Path
from re import fullmatch

from psycopg import ProgrammingError
from psycopg.conninfo import make_conninfo
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from doghouse.telemetry import Identifier

MAX_PASSWORD_LENGTH = 128
CONTAINER_SECRETS = Path("/run/secrets")


class Settings(BaseSettings):
    """Runtime settings for the API and database administration commands."""

    model_config = SettingsConfigDict(
        env_prefix="DOGHOUSE_",
        env_file=".env",
        env_file_encoding="utf-8",
        secrets_dir=CONTAINER_SECRETS if CONTAINER_SECRETS.is_dir() else None,
        extra="ignore",
        hide_input_in_errors=True,
    )

    database_dsn: SecretStr | None = None
    database_password: SecretStr | None = None
    display_timezone: str = "America/New_York"
    display_device_id: Identifier = "doghouse-01"
    display_read_token: SecretStr | None = None
    session_secret: SecretStr | None = None
    session_cookie_secure: bool = True
    min_password_length: int = Field(default=15, ge=8, le=MAX_PASSWORD_LENGTH)

    @field_validator("session_secret")
    @classmethod
    def validate_session_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value().encode()) < 32:
            raise ValueError(
                "Use a randomly generated session secret of at least 32 bytes"
            )
        return value

    @field_validator("display_read_token")
    @classmethod
    def validate_display_read_token(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and not fullmatch(
            r"[0-9a-f]{64}", value.get_secret_value()
        ):
            raise ValueError("Generate the display token with openssl rand -hex 32")
        return value

    def require_database_dsn(self) -> str:
        if self.database_dsn is None or not self.database_dsn.get_secret_value():
            raise ValueError(
                "Set DOGHOUSE_DATABASE_DSN to a PostgreSQL connection string"
            )
        password = (
            self.database_password.get_secret_value()
            if self.database_password is not None
            else None
        )
        try:
            return make_conninfo(
                self.database_dsn.get_secret_value(), password=password
            )
        except ProgrammingError:
            raise ValueError("DOGHOUSE_DATABASE_DSN is invalid") from None
