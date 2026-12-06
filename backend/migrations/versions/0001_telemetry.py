"""Create the device registry and environmental readings."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE devices (
            device_id varchar(64) PRIMARY KEY
                CHECK (device_id ~ '^[a-zA-Z0-9][a-zA-Z0-9_.-]*$'),
            token_digest bytea UNIQUE CHECK (octet_length(token_digest) = 32)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE sensor_readings (
            device_id varchar(64) NOT NULL REFERENCES devices (device_id),
            reading_id varchar(64) NOT NULL
                CHECK (reading_id ~ '^[a-zA-Z0-9][a-zA-Z0-9_.-]*$'),
            sensor_model varchar(64) NOT NULL CHECK (length(sensor_model) > 0),
            measured_at timestamptz,
            received_at timestamptz NOT NULL,
            temperature_celsius double precision NOT NULL
                CHECK (temperature_celsius BETWEEN -40 AND 125),
            humidity_percent double precision NOT NULL
                CHECK (humidity_percent BETWEEN 0 AND 100),
            wifi_rssi_dbm smallint CHECK (wifi_rssi_dbm BETWEEN -127 AND 0),
            uptime_seconds bigint CHECK (uptime_seconds >= 0),
            firmware_version varchar(64) CHECK (length(firmware_version) > 0),
            PRIMARY KEY (device_id, reading_id)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE sensor_readings")
    op.execute("DROP TABLE devices")
