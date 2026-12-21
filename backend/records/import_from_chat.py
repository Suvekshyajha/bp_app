"""Copy the journal and tracker data that used to live in the chat database into the records database.

Run it once, from backend/records, with the records service STOPPED:

    python import_from_chat.py --dry-run            # counts only, nothing is written
    python import_from_chat.py                      # the real copy
    python import_from_chat.py --user <user id>     # one user only

Both sets of keys are needed, because the two services encrypt with different keys:
  CHAT_ENCRYPTION_KEYS     reads the old chat database (the source)
  RECORDS_ENCRYPTION_KEYS  encrypts what is written (the target; the same value the service uses)
The source is DATABASE_URL (Postgres) if set, else CHAT_DB_PATH, else ../retriever/chat.db, or give
--source (a database address or a SQLite file). The target is the records service's own database
(RECORDS_DATABASE_URL, else records.db). Set them in backend/records/.env or the environment.

Only reads the source: it never changes or drops the old tables. Safe to run again: a row that is
already in the records database (same id) is left as it is. Keeps ids, message and chat links, moods,
tags, search vectors and times. Lists: a user's default list is matched to the one the records service
already made, and a list with the same name is reused, so nothing is doubled. Never prints text.
"""

import argparse
import logging
import os
import sys
from pathlib import Path

# The target's keys are the records service's own (named before anything is encrypted)
os.environ.setdefault("ENCRYPTION_KEYS_VAR", "RECORDS_ENCRYPTION_KEYS")

from dotenv import load_dotenv  # noqa: E402
from sqlalchemy import MetaData, Table, create_engine, inspect, select  # noqa: E402

load_dotenv()

from common import crypto  # noqa: E402
from database import SessionLocal, prepare_schema  # noqa: E402
from models import JournalEntry, TrackerList, TrackerRecord, UnitRate  # noqa: E402

logger = logging.getLogger(__name__)

HERE = Path(__file__).resolve().parent

# Columns that are encrypted in the source and are read with the chat key
LIST_SECRET = ("name", "budget", "budget_unit")
RECORD_SECRET = ("amount", "unit", "category", "note", "detail")
JOURNAL_SECRET = ("title", "content", "mood", "tags", "vector")
RATE_SECRET = ("unit_a", "unit_b", "per")


class ImportFailed(RuntimeError):
    """The copy could not start (missing keys, no source)."""


def source_url(given: str | None = None) -> str:
    """Where the old data is: an address or a SQLite file."""

    raw = (given or os.getenv("DATABASE_URL", "")).strip()

    if not raw:
        raw = os.getenv("CHAT_DB_PATH", "").strip() or str(HERE.parent / "retriever" / "chat.db")

    if "://" in raw:
        return raw

    if not Path(raw).is_file():
        raise ImportFailed("The source database file was not found. Give --source.")

    return "sqlite:///" + Path(raw).resolve().as_posix()


class Source:
    """The old chat database, read only, with the chat key."""

    def __init__(self, url: str, cipher):
        self.engine = create_engine(url)
        self.cipher = cipher
        self.tables = set(inspect(self.engine).get_table_names())

    def rows(self, name: str, secret: tuple[str, ...], user: str | None):
        """Every row of a table as a dict, the encrypted columns read to plain text. Nothing when the
        table is not there (a database that never had it)."""

        if name not in self.tables:
            return

        table = Table(name, MetaData(), autoload_with=self.engine)
        query = select(table)

        if user:
            query = query.where(table.c.user_id == user)

        with self.engine.connect() as connection:
            for row in connection.execute(query).mappings():
                found = dict(row)

                for column in secret:
                    if found.get(column) is not None:
                        found[column] = crypto.read_with(self.cipher, found[column], "CHAT_ENCRYPTION_KEYS")

                yield found


def _same_name(left: str, right: str) -> bool:
    return " ".join(str(left).split()).casefold() == " ".join(str(right).split()).casefold()


def _copy_lists(db, source: Source, user: str | None, counts: dict) -> dict[tuple[str, str], str]:
    """Lists first: records point at them. Returns {(user, old list id): list id in the records database}."""

    mapping: dict[tuple[str, str], str] = {}

    for old in source.rows("tracker_lists", LIST_SECRET, user):
        key = (old["user_id"], old["id"])
        held = db.query(TrackerList).filter(TrackerList.user_id == old["user_id"]).all()
        found = db.get(TrackerList, old["id"])

        if found is not None and found.user_id == old["user_id"]:
            mapping[key] = found.id
            counts["lists_already"] += 1
            continue

        # The service made its own default list, or the user has one of this name: use it
        twin = next(
            (row for row in held if (old.get("is_default") and row.is_default) or _same_name(row.name, old["name"])),
            None,
        )

        if twin is not None:
            mapping[key] = twin.id
            counts["lists_merged"] += 1
            continue

        db.add(TrackerList(
            id=old["id"], user_id=old["user_id"], name=old["name"], kind=old["kind"],
            is_default=bool(old.get("is_default")), checklist=old.get("checklist"),
            budget=old.get("budget"), budget_unit=old.get("budget_unit"), created_at=old.get("created_at"),
        ))
        db.flush()
        mapping[key] = old["id"]
        counts["lists"] += 1

    return mapping


def _copy_records(db, source: Source, user: str | None, lists: dict, counts: dict) -> None:
    for old in source.rows("tracker_records", RECORD_SECRET, user):
        found = db.get(TrackerRecord, old["id"])

        if found is not None:
            counts["records_already"] += 1
            continue

        list_id = old.get("list_id")
        mapped = lists.get((old["user_id"], list_id)) if list_id else None

        if list_id and mapped is None:
            counts["records_without_list"] += 1  # its list was deleted: it goes to the default list

        db.add(TrackerRecord(
            id=old["id"], user_id=old["user_id"], entry_date=old["entry_date"], amount=old["amount"],
            unit=old.get("unit") or "", category=old["category"], note=old.get("note"), list_id=mapped,
            done=old.get("done"), detail=old.get("detail"), message_id=old.get("message_id"),
            conversation_id=old.get("conversation_id"), created_at=old.get("created_at"),
            updated_at=old.get("updated_at"),
        ))
        counts["records"] += 1


def _copy_journal(db, source: Source, user: str | None, counts: dict) -> None:
    for old in source.rows("journal_entries", JOURNAL_SECRET, user):
        if db.get(JournalEntry, old["id"]) is not None:
            counts["journal_already"] += 1
            continue

        db.add(JournalEntry(
            id=old["id"], user_id=old["user_id"], entry_date=old["entry_date"], title=old.get("title") or "",
            content=old.get("content") or "", message_id=old.get("message_id"),
            conversation_id=old.get("conversation_id"), user_edited=old.get("user_edited"), mood=old.get("mood"),
            tags=old.get("tags"), vector=old.get("vector"), created_at=old.get("created_at"),
            updated_at=old.get("updated_at"),
        ))
        counts["journal"] += 1


def _copy_rates(db, source: Source, user: str | None, counts: dict) -> None:
    for old in source.rows("unit_rates", RATE_SECRET, user):
        if db.get(UnitRate, old["id"]) is not None:
            counts["rates_already"] += 1
            continue

        db.add(UnitRate(
            id=old["id"], user_id=old["user_id"], unit_a=old["unit_a"], unit_b=old["unit_b"], per=old["per"],
            created_at=old.get("created_at"),
        ))
        counts["rates"] += 1


NAMES = (
    "lists", "lists_merged", "lists_already", "records", "records_already", "records_without_list",
    "journal", "journal_already", "rates", "rates_already",
)


def run(url: str, chat_keys: str, dry_run: bool = False, user: str | None = None) -> dict:
    """Copy everything. Returns the counts. With dry_run nothing is kept."""

    cipher = crypto.make_cipher(chat_keys, "CHAT_ENCRYPTION_KEYS")
    crypto.check_configured()  # the target's keys
    prepare_schema()

    counts = dict.fromkeys(NAMES, 0)
    source = Source(url, cipher)

    with SessionLocal() as db:
        try:
            lists = _copy_lists(db, source, user, counts)
            _copy_records(db, source, user, lists, counts)
            _copy_journal(db, source, user, counts)
            _copy_rates(db, source, user, counts)
            db.flush()
        except Exception:
            db.rollback()
            raise

        if dry_run:
            db.rollback()
        else:
            db.commit()

    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copy journal and tracker data from the chat database.")
    parser.add_argument("--source", help="the old chat database: an address, or a SQLite file")
    parser.add_argument("--user", help="copy one user only")
    parser.add_argument("--dry-run", action="store_true", help="count only; write nothing")
    args = parser.parse_args(argv)

    try:
        url = source_url(args.source)
        counts = run(url, os.getenv("CHAT_ENCRYPTION_KEYS", ""), args.dry_run, args.user)
    except (ImportFailed, crypto.EncryptionConfigError) as error:
        print(f"Stopped, nothing was written: {error}", file=sys.stderr)
        return 1

    print("DRY RUN: nothing was written." if args.dry_run else "Done.")

    for name in NAMES:
        print(f"  {name.replace('_', ' '):24} {counts[name]}")

    print("The old tables were not touched. Check the counts, then drop them yourself when you are sure.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
