"""The records service's own database.

Journal entries, tracker lists, tracker records and unit rates live here and
nowhere else. It is a different database from the chat service's: set
RECORDS_DATABASE_URL (a postgresql:// address) or, in development, it is the
SQLite file records.db. It never falls back to the chat service's DATABASE_URL.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from common.database import create_schema, make_engine

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.getenv("RECORDS_DB_PATH", BASE_DIR / "records.db"))
engine = make_engine(DATABASE_PATH, url_var="RECORDS_DATABASE_URL")

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def prepare_schema() -> None:
    """Make the missing tables and indexes. The tables are new here, so there are no old columns to add."""

    import models  # noqa: F401  (registers the tables)

    create_schema(engine, Base.metadata)
