import argparse
from secrets import token_urlsafe

from psycopg import Error, connect
from pydantic import TypeAdapter, ValidationError

from doghouse.config import Settings
from doghouse.database.telemetry import token_digest
from doghouse.telemetry import Identifier


def main() -> None:
    """Manage the registry directly through an administrative PostgreSQL connection."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("register", "rotate", "revoke"))
    parser.add_argument("device_id")
    args = parser.parse_args()
    try:
        device_id = TypeAdapter(Identifier).validate_python(args.device_id)
    except ValidationError:
        parser.error(
            "device_id must be a 1–64 character identifier starting with a letter or digit"
        )

    credential = None if args.action == "revoke" else token_urlsafe(32)
    digest = None if credential is None else token_digest(credential)

    try:
        with connect(Settings().require_database_dsn(), connect_timeout=3) as conn:
            if args.action == "register":
                result = conn.execute(
                    """
                    INSERT INTO devices (device_id, token_digest) VALUES (%s, %s)
                    ON CONFLICT (device_id) DO NOTHING
                    """,
                    (device_id, digest),
                )
            else:
                result = conn.execute(
                    "UPDATE devices SET token_digest = %s WHERE device_id = %s",
                    (digest, device_id),
                )
    except ValueError as exc:
        parser.error(str(exc))
    except Error as exc:
        parser.exit(1, f"Could not update device registry ({type(exc).__name__}).\n")

    if result.rowcount != 1:
        reason = (
            "Device is already registered."
            if args.action == "register"
            else "Unknown device."
        )
        parser.exit(1, f"{reason}\n")
    if credential is not None:
        print(credential)
    else:
        print(f"Revoked {device_id}.")


if __name__ == "__main__":
    main()
