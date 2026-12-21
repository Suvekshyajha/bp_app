"""Starting on a database adds the chat tables (and no record tables)."""

from sqlalchemy import inspect

from database import Base, engine, prepare_schema
import models  # noqa: F401  (registers the tables)

