"""The database connection shared by the three services.

With DATABASE_URL set (a postgresql:// address, for example from Neon) every
service uses that Postgres database. Without it each service keeps its own
SQLite file, which is the default on a developer's machine.

The services use different table names, so they can share one database.

With APP_ENV=production a missing DATABASE_URL stops the service instead:
the hosted container has no lasting disk, so SQLite would lose every account,
chat and document at the next restart. ALLOW_SQLITE_IN_PRODUCTION=true allows
it anyway, for a throwaway demo.
"""

import logging
import os
import sqlite3
import time
from datetime import timezone
from pathlib import Path

from sqlalchemy import DateTime, create_engine, event, text
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool
from sqlalchemy.types import TypeDecorator

__all__ = [
    "UTCDateTime", "make_engine", "create_schema", "clean_database_url", "describe_url",
]

logger = logging.getLogger(__name__)

# Any number, as long as every process uses the same one (see create_schema)
SCHEMA_LOCK_ID = 7_421_905


class UTCDateTime(TypeDecorator):
    """A time stored as UTC without a timezone label, in both databases.

    Postgres would otherwise shift an aware time into the connection's time
    zone before dropping the label.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)

        return value


def clean_database_url(raw: str) -> str:
    """The address without surrounding spaces and one pair of matching
    quotes, which are easy to paste into a .env file or a host's settings."""

    url = raw.strip()

    if len(url) >= 2 and url[0] == url[-1] and url[0] in "\"'":
        url = url[1:-1].strip()

    return url


def describe_url(url: str | URL) -> str:
    """host:port/database for messages. Never the user name or password."""

    try:
        parsed = make_url(url)
    except Exception:
        return "(unreadable address)"

    host = parsed.host or "localhost"
    port = f":{parsed.port}" if parsed.port else ""
    return f"{host}{port}/{parsed.database or ''}"


def connection_error(error: DBAPIError, url: str | URL) -> RuntimeError:
    """A connection failure as a message that is safe to log.

    The driver's first line (for example "password authentication failed for
    user ...") says what went wrong; the password is masked in case it ever
    appears. Raise it `from None` so the original, which carries the address,
    is not chained.
    """

    reason = str(getattr(error, "orig", None) or error).strip().splitlines()
    reason = reason[0] if reason else type(error).__name__

    try:
        password = make_url(url).password
    except Exception:
        password = None
    if password:
        reason = reason.replace(str(password), "***")

    return RuntimeError(f"Could not connect to the database at {describe_url(url)}: {reason}")


def _postgres_engine(url: str) -> Engine:
    # Never put the address in a message: it holds the password. `from None`
    # also keeps the original error (which may quote it) out of tracebacks.
    try:
        parsed = make_url(url)
    except Exception:
        raise ValueError("DATABASE_URL is not a valid postgresql:// address") from None

    if parsed.get_backend_name() not in ("postgresql", "postgres"):
        raise ValueError("DATABASE_URL must start with postgresql://")

    return create_engine(
        parsed.set(drivername="postgresql+psycopg"),
        pool_size=5,
        max_overflow=10,
        # A hosted database drops idle connections (Neon sleeps after a few
        # minutes), so each one is checked before use and replaced if old
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args={
            "connect_timeout": 15,  # a sleeping database needs a moment
            # Safe behind a connection pooler such as the "-pooler" address
            "prepare_threshold": None,
        },
    )


def _use_wal(cursor) -> None:
    """Only the first connection to a new file changes the mode. SQLite does not wait for a lock there, whatever
    the timeout is, so processes that start together have to try again."""

    for tries_left in reversed(range(100)):
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as error:
            if "locked" not in str(error) or not tries_left:
                raise
            time.sleep(0.05)


def _sqlite_engine(path: Path, busy_timeout_ms: int | None) -> Engine:
    engine = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False},
        poolclass=NullPool,  # no pool: every connection is real, closed for real
    )

    # Runs on every new connection: WAL lets readers and a writer work together
    @event.listens_for(engine, "connect")
    def set_sqlite_pragmas(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        _use_wal(cursor)
        cursor.execute("PRAGMA foreign_keys=ON")

        if busy_timeout_ms is not None:
            cursor.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")

        cursor.close()

    return engine


def make_engine(sqlite_path: Path, busy_timeout_ms: int | None = None, url_var: str = "DATABASE_URL") -> Engine:
    """Postgres if the setting `url_var` (DATABASE_URL unless a service has its
    own database) is set, otherwise the SQLite file given.

    Load the .env file before calling this.
    """

    url = clean_database_url(os.getenv(url_var, ""))

    if url:
        return _postgres_engine(url)

    _check_sqlite_allowed(url_var)
    return _sqlite_engine(sqlite_path, busy_timeout_ms)


def _check_sqlite_allowed(url_var: str = "DATABASE_URL") -> None:
    """Refuse SQLite in production, where its file does not survive a restart."""

    if os.getenv("APP_ENV", "").strip().lower() != "production":
        return

    if os.getenv("ALLOW_SQLITE_IN_PRODUCTION", "").strip().lower() == "true":
        logger.warning(
            f"APP_ENV=production without {url_var}: using SQLite because "
            "ALLOW_SQLITE_IN_PRODUCTION=true. All data is lost at every restart."
        )
        return

    raise RuntimeError(
        f"{url_var} is required in production; SQLite data would be lost "
        f"on restart. Set {url_var} to a postgresql:// address (or "
        "ALLOW_SQLITE_IN_PRODUCTION=true for a throwaway demo)."
    )


def create_schema(engine: Engine, metadata) -> None:
    """Create the missing tables and indexes.

    Several processes start at once. A lock makes them take turns, because two
    of them creating the same table at the same moment fails.
    """

    # The first connection of every service happens here. Its errors can
    # quote the address, so they are replaced by a safe message.
    try:
        connection = engine.connect()
    except DBAPIError as error:
        raise connection_error(error, engine.url) from None

    with connection, connection.begin():
        if connection.dialect.name == "postgresql":
            connection.execute(
                text("SELECT pg_advisory_xact_lock(:id)"), {"id": SCHEMA_LOCK_ID}
            )
        elif connection.dialect.name == "sqlite":
            # The file's only write lock, before create_all looks which tables are there
            connection.exec_driver_sql("BEGIN IMMEDIATE")

        metadata.create_all(bind=connection)

        # create_all skips tables that already exist, so it would never add a
        # new index to an old database
        for table in metadata.sorted_tables:
            for index in table.indexes:
                index.create(bind=connection, checkfirst=True)
