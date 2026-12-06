from alembic import context
from psycopg import connect
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from doghouse.config import Settings


def run_migrations() -> None:
    if context.is_offline_mode():
        context.configure(dialect_name="postgresql")
        with context.begin_transaction():
            context.run_migrations()
        return

    dsn = Settings().require_database_dsn()
    engine = create_engine(
        "postgresql+psycopg://",
        creator=lambda: connect(dsn, connect_timeout=3),
        poolclass=NullPool,
        hide_parameters=True,
    )
    try:
        with engine.connect() as connection:
            context.configure(connection=connection)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
