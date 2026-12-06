"""Index the device's measurement history and last receipt."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE INDEX sensor_readings_by_measurement
        ON sensor_readings (device_id, measured_at DESC) WHERE measured_at IS NOT NULL
        """)
    op.execute("""
        CREATE INDEX sensor_readings_by_receipt
        ON sensor_readings (device_id, received_at DESC)
        """)


def downgrade() -> None:
    op.execute("DROP INDEX sensor_readings_by_receipt")
    op.execute("DROP INDEX sensor_readings_by_measurement")
