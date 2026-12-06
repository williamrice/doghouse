import argparse
import re
import warnings
from getpass import GetPassWarning, getpass
from uuid import uuid4

from argon2 import PasswordHasher
from psycopg import Error, connect

from doghouse.config import MAX_PASSWORD_LENGTH, Settings

passwords = PasswordHasher()
USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}")


def provision_account(
    dsn: str, username: str, password: str, *, admin: bool, min_password_length: int
) -> bool:
    """Create a household account without overwriting existing credentials."""
    if not USERNAME.fullmatch(username):
        raise ValueError(
            "Use a username of 1–64 lowercase letters, digits, dots, dashes, or underscores, beginning with a letter or digit."
        )
    if not min_password_length <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"Use a password of {min_password_length}–{MAX_PASSWORD_LENGTH} characters."
        )

    password_hash = passwords.hash(password)
    with connect(dsn, connect_timeout=3) as conn:
        result = conn.execute(
            """
            INSERT INTO dashboard_accounts (account_id, username, password_hash, is_admin)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (uuid4(), username, password_hash, admin),
        )
        return result.rowcount == 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Provision a Doghouse dashboard account."
    )
    parser.add_argument("action", choices=("seed-admin", "create-user"))
    parser.add_argument("username")
    args = parser.parse_args()

    try:
        with warnings.catch_warnings(action="error", category=GetPassWarning):
            password = getpass("Password: ")
            confirmation = getpass("Confirm password: ")
        if password != confirmation:
            parser.error("Passwords do not match")
        settings = Settings()
        added = provision_account(
            settings.require_database_dsn(),
            args.username,
            password,
            admin=args.action == "seed-admin",
            min_password_length=settings.min_password_length,
        )
    except GetPassWarning, EOFError:
        parser.exit(
            1, "Run account provisioning in a terminal with hidden password input.\n"
        )
    except ValueError as exc:
        parser.error(str(exc))
    except Error as exc:
        parser.exit(1, f"Could not provision account ({type(exc).__name__}).\n")

    if added:
        print("Account created.")
    elif args.action == "seed-admin":
        print(
            "An admin already exists or the username is taken. Existing accounts were preserved."
        )
    else:
        parser.exit(1, "That username is already in use.\n")


if __name__ == "__main__":
    main()
