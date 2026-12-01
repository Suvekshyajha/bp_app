"""Check that DATABASE_URL works, without ever printing the password.

Run from a service folder (its .env is read), or with DATABASE_URL set:

    python -m common.db_check

Prints "database ok: host:port/database" and exits 0, or prints a safe error
and exits 1. Useful after changing the address, locally or in Render's shell.
"""

import os
import sys
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from common import database


def main() -> int:
    try:
        from dotenv import load_dotenv

        # Only the .env in the current folder, never one found further up
        load_dotenv(Path.cwd() / ".env")
    except ImportError:
        pass

    url = database.clean_database_url(os.getenv("DATABASE_URL", ""))

    if not url:
        print("DATABASE_URL is not set; the services would use SQLite files.", file=sys.stderr)
        return 1

    try:
        engine = database._postgres_engine(url)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1

    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except DBAPIError as error:
        print(database.connection_error(error, url), file=sys.stderr)
        return 1
    finally:
        engine.dispose()

    print(f"database ok: {database.describe_url(url)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
