"""Create weather collections, observations and forecasts, and a shared API budget."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE weather_collections (
            kind text NOT NULL CHECK (kind IN ('current', 'forecast')),
            scheduled_at timestamptz NOT NULL,
            retrieved_at timestamptz NOT NULL,
            PRIMARY KEY (kind, scheduled_at)
        )
        """)
    op.execute("""
        CREATE TABLE weather_points (
            kind text NOT NULL,
            scheduled_at timestamptz NOT NULL,
            valid_at timestamptz NOT NULL,
            temperature_celsius double precision NOT NULL,
            humidity_percent smallint NOT NULL CHECK (humidity_percent BETWEEN 0 AND 100),
            details jsonb NOT NULL,
            PRIMARY KEY (kind, scheduled_at, valid_at),
            FOREIGN KEY (kind, scheduled_at) REFERENCES weather_collections
        )
        """)
    op.execute("CREATE INDEX weather_points_by_time ON weather_points (kind, valid_at)")
    op.execute("""
        CREATE TABLE weather_request_budget (
            singleton boolean PRIMARY KEY CHECK (singleton),
            utc_day date NOT NULL,
            calls integer NOT NULL CHECK (calls > 0),
            retry_after timestamptz
        )
        """)


def downgrade() -> None:
    op.execute("DROP TABLE weather_request_budget")
    op.execute("DROP TABLE weather_points")
    op.execute("DROP TABLE weather_collections")
