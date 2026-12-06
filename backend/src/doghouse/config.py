from psycopg import ProgrammingError
from psycopg.conninfo import make_conninfo
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the API and database administration commands."""

    model_config = SettingsConfigDict(
        env_prefix="DOGHOUSE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    database_dsn: SecretStr | None = None
    database_password: SecretStr | None = None
    display_timezone: str = "America/New_York"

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
