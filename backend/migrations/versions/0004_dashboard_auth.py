"""Store dashboard accounts, active sessions, and login rate limits."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE dashboard_accounts (
            account_id uuid PRIMARY KEY,
            username varchar(64) NOT NULL UNIQUE
                CHECK (username ~ '^[a-z0-9][a-z0-9_.-]*$'),
            password_hash text NOT NULL,
            is_admin boolean NOT NULL
        )
        """)
    op.execute("""
        CREATE UNIQUE INDEX dashboard_single_admin
        ON dashboard_accounts (is_admin) WHERE is_admin
        """)
    op.execute("""
        CREATE TABLE dashboard_sessions (
            session_id uuid PRIMARY KEY,
            account_id uuid NOT NULL REFERENCES dashboard_accounts ON DELETE CASCADE,
            expires_at timestamptz NOT NULL
        )
        """)
    op.execute(
        "CREATE INDEX dashboard_sessions_by_expiry ON dashboard_sessions (expires_at)"
    )
    op.execute("""
        CREATE TABLE dashboard_login_attempts (
            client_key bytea PRIMARY KEY,
            window_started timestamptz NOT NULL,
            attempts integer NOT NULL CHECK (attempts > 0)
        )
        """)
    op.execute("""
        CREATE INDEX dashboard_login_attempts_by_window
        ON dashboard_login_attempts (window_started)
        """)


def downgrade() -> None:
    op.execute("DROP TABLE dashboard_login_attempts")
    op.execute("DROP TABLE dashboard_sessions")
    op.execute("DROP TABLE dashboard_accounts")
