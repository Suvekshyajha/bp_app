"""The records service's own database.

Journal entries, tracker lists, tracker records and unit rates live here and
nowhere else. It is a different database from the chat service's: set
RECORDS_DATABASE_URL (a postgresql:// address) or, in development, it is the
SQLite file records.db. It never falls back to the chat service's DATABASE_URL.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import inspect
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from common.database import create_schema, make_engine

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.getenv("RECORDS_DB_PATH", BASE_DIR / "records.db"))
engine = make_engine(DATABASE_PATH, url_var="RECORDS_DATABASE_URL")

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


# create_all() makes missing tables but never adds a column to a table that already exists, so columns
# added after a table's first release are listed here and added when the service starts
NEW_COLUMNS = [
    # (table, column, SQL type)
    ("study_cards", "topic", "TEXT"),
    ("study_cards", "origin", "VARCHAR"),
    ("tracker_lists", "space_id", "VARCHAR"),
    ("journal_entries", "space_id", "VARCHAR"),
]


def migrate_schema() -> None:
    with engine.begin() as connection:
        for table, column, sql_type in NEW_COLUMNS:
            inspector = inspect(connection)

            if not inspector.has_table(table):
                continue

            if column not in {item["name"] for item in inspector.get_columns(table)}:
                connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")


def prepare_schema() -> None:
    """Add the missing columns, then make the missing tables and indexes."""

    import models  # noqa: F401  (registers the tables)

    migrate_schema()
    create_schema(engine, Base.metadata)
