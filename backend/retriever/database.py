import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import inspect
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from common.database import create_schema, make_engine


load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

# The chat service owns this file (conversations and messages).
# Set CHAT_DB_PATH to keep it somewhere else.
DATABASE_PATH = Path(os.getenv("CHAT_DB_PATH", BASE_DIR / "chat.db"))
# DATABASE_URL set: Postgres. Not set: the SQLite file above.
engine = make_engine(DATABASE_PATH)


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


class Base(DeclarativeBase):
    pass



# create_all() makes missing TABLES but never adds a column to a table that
# already exists. Columns added after the first release are listed here and
# added to old databases when the service (or a script) starts.
NEW_COLUMNS = [
    # (table, column, SQL type)
    ("messages", "context", "TEXT"),
    ("messages", "forgotten", "BOOLEAN"),
    ("messages", "attachments", "TEXT"),
    ("messages", "cards", "TEXT"),
    ("conversations", "summary", "TEXT"),
    ("conversations", "summary_until", "VARCHAR"),
    ("conversations", "summary_version", "INTEGER"),
    ("conversations", "continued_from", "VARCHAR"),
    ("conversations", "continued_to", "VARCHAR"),
    ("conversations", "carried_summary", "TEXT"),
    ("conversations", "carried_version", "INTEGER"),
    ("journal_entries", "message_id", "VARCHAR"),
    ("tracker_lists", "checklist", "BOOLEAN"),
    ("tracker_lists", "budget", "TEXT"),
    ("tracker_lists", "budget_unit", "TEXT"),
    ("tracker_records", "list_id", "VARCHAR"),
    ("tracker_records", "done", "BOOLEAN"),
    ("tracker_records", "detail", "TEXT"),
    ("journal_entries", "conversation_id", "VARCHAR"),
    ("journal_entries", "user_edited", "BOOLEAN"),
    ("journal_entries", "vector", "TEXT"),
    ("journal_entries", "mood", "TEXT"),
    ("journal_entries", "tags", "TEXT"),
]


def migrate_schema() -> None:
    with engine.begin() as connection:
        for table, column, sql_type in NEW_COLUMNS:
            inspector = inspect(connection)

            if not inspector.has_table(table):
                continue

            existing = {item["name"] for item in inspector.get_columns(table)}

            if column not in existing:
                connection.exec_driver_sql(
                    f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}"
                )


def prepare_schema() -> None:
    """Bring the database up to date at start.

    Columns first: create_schema also builds the indexes, and an index on a
    new column cannot be built on an old table that does not have it yet.
    On an empty database migrate_schema does nothing.
    """

    migrate_schema()
    create_schema(engine, Base.metadata)

