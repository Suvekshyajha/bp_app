"""Copying the old journal and tracker data from the chat database into the records database."""

import hashlib
import sqlite3
from datetime import date

import pytest
from cryptography.fernet import Fernet, MultiFernet

import import_from_chat as importer
import tracker_lists
from common import crypto
from database import SessionLocal
from models import JournalEntry, TrackerList, TrackerRecord, UnitRate

CHAT_KEY = Fernet.generate_key().decode()
CHAT = MultiFernet([Fernet(CHAT_KEY.encode())])
A, B = "user-a", "user-b"

OLD_TABLES = (
    "CREATE TABLE tracker_lists (id VARCHAR PRIMARY KEY, user_id VARCHAR NOT NULL, name TEXT NOT NULL, kind VARCHAR NOT NULL, "
    "is_default BOOLEAN NOT NULL, checklist BOOLEAN, budget TEXT, budget_unit TEXT, created_at DATETIME)",
    "CREATE TABLE tracker_records (id VARCHAR PRIMARY KEY, user_id VARCHAR NOT NULL, entry_date DATE NOT NULL, amount TEXT NOT NULL, "
    "unit TEXT NOT NULL, category TEXT NOT NULL, note TEXT, list_id VARCHAR, done BOOLEAN, detail TEXT, message_id VARCHAR, "
    "conversation_id VARCHAR, created_at DATETIME, updated_at DATETIME)",
    "CREATE TABLE journal_entries (id VARCHAR PRIMARY KEY, user_id VARCHAR NOT NULL, entry_date DATE NOT NULL, title TEXT NOT NULL, "
    "content TEXT NOT NULL, message_id VARCHAR, conversation_id VARCHAR, user_edited BOOLEAN, mood TEXT, tags TEXT, vector TEXT, "
    "created_at DATETIME, updated_at DATETIME)",
    "CREATE TABLE unit_rates (id VARCHAR PRIMARY KEY, user_id VARCHAR NOT NULL, unit_a TEXT NOT NULL, unit_b TEXT NOT NULL, "
    "per TEXT NOT NULL, created_at DATETIME)",
)
STAMP = "2026-12-05 10:30:00.000000"


def enc(text):
    return None if text is None else crypto.PREFIX + CHAT.encrypt(text.encode()).decode()


@pytest.fixture
def old(tmp_path):
    """An old chat database with a little of everything, made with the chat key."""

    path = tmp_path / "chat.db"
    db = sqlite3.connect(path)

    for statement in OLD_TABLES:
        db.execute(statement)

    db.executemany("INSERT INTO tracker_lists VALUES (?,?,?,?,?,?,?,?,?)", [
        ("L-default", A, enc("Expenses"), "spending", 1, None, enc("5000"), enc("Rs"), STAMP),
        ("L-gym", A, enc("Gym"), "workout", 0, None, None, None, STAMP),
        ("L-groceries", B, enc("Groceries"), "spending", 0, 1, None, None, STAMP),
    ])
    db.executemany("INSERT INTO tracker_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
        ("R1", A, "2026-12-05", enc("450"), enc("Rs"), enc("lunch"), enc("with Sam"), "L-default", None, None, "m1", "c1", STAMP, STAMP),
        ("R2", A, "2026-12-06", enc("1"), enc(""), enc("squat"), None, "L-gym", None, enc('{"sets": 3, "reps": 5}'), "m2", "c1", STAMP, STAMP),
        ("R3", A, "2026-12-07", enc("20"), enc("Rs"), enc("tea"), None, None, None, None, None, None, STAMP, STAMP),  # no list yet
        ("R4", B, "2026-12-05", enc("60"), enc("Rs"), enc("milk"), None, "L-groceries", 1, None, "m9", "c9", STAMP, STAMP),
    ])
    db.executemany("INSERT INTO journal_entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
        ("J1", A, "2026-12-05", enc("Walk"), enc("Went out in the rain"), "m1", "c1", 0, enc("4"), enc('["calm"]'), enc("VEC"), STAMP, STAMP),
        ("J2", B, "2026-12-06", enc("Book"), enc("Read a chapter"), None, None, 1, None, None, None, STAMP, STAMP),
    ])
    db.execute("INSERT INTO unit_rates VALUES (?,?,?,?,?,?)", ("U1", A, enc("inr"), enc("rs"), enc("1.6"), STAMP))
    db.commit()
    db.close()

    return str(path)


def url(path):
    return "sqlite:///" + path.replace("\\", "/")


def run(path, **options):
    return importer.run(url(path), CHAT_KEY, **options)


def fingerprint(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_everything_is_copied_and_readable_with_the_records_key(old):
    counts = run(old)

    assert (counts["lists"], counts["records"], counts["journal"], counts["rates"]) == (3, 4, 2, 1)

    with SessionLocal() as db:
        lunch = db.get(TrackerRecord, "R1")
        assert (lunch.user_id, lunch.amount, lunch.unit, lunch.category, lunch.note) == (A, "450", "Rs", "lunch", "with Sam")
        assert (lunch.entry_date, lunch.list_id, lunch.message_id, lunch.conversation_id) == (date(2026, 12, 5), "L-default", "m1", "c1")
        assert db.get(TrackerRecord, "R2").detail == '{"sets": 3, "reps": 5}'
        assert db.get(TrackerRecord, "R4").done is True

        walk = db.get(JournalEntry, "J1")
        assert (walk.title, walk.content, walk.mood, walk.tags, walk.vector) == ("Walk", "Went out in the rain", "4", '["calm"]', "VEC")
        assert (walk.message_id, walk.conversation_id) == ("m1", "c1")

        default = db.get(TrackerList, "L-default")
        assert (default.name, default.budget, default.budget_unit, default.is_default) == ("Expenses", "5000", "Rs", True)
        assert db.get(TrackerList, "L-groceries").checklist is True
        assert db.get(UnitRate, "U1").per == "1.6"


def test_the_copy_is_encrypted_with_the_records_key_not_the_chat_key(old):
    run(old)

    with SessionLocal() as db:
        raw = db.connection().exec_driver_sql("SELECT amount, category FROM tracker_records WHERE id = 'R1'").fetchone()

    for value in raw:
        assert value.startswith(crypto.PREFIX)
        assert crypto.decrypt(value) in {"450", "lunch"}
        with pytest.raises(Exception):
            CHAT.decrypt(value[len(crypto.PREFIX):].encode())  # the chat key cannot read it


def test_running_it_again_adds_nothing(old):
    run(old)
    again = run(old)

    assert (again["lists"], again["records"], again["journal"], again["rates"]) == (0, 0, 0, 0)
    assert (again["lists_already"], again["records_already"], again["journal_already"], again["rates_already"]) == (3, 4, 2, 1)

    with SessionLocal() as db:
        assert db.query(TrackerRecord).count() == 4 and db.query(JournalEntry).count() == 2


def test_a_dry_run_counts_but_writes_nothing(old):
    counts = run(old, dry_run=True)

    assert (counts["lists"], counts["records"], counts["journal"], counts["rates"]) == (3, 4, 2, 1)

    with SessionLocal() as db:
        assert db.query(TrackerRecord).count() == db.query(JournalEntry).count() == db.query(TrackerList).count() == 0


def test_the_old_database_is_never_changed(old):
    before = fingerprint(old)

    run(old)
    run(old, dry_run=True)

    assert fingerprint(old) == before


def test_one_user_only(old):
    counts = run(old, user=B)

    assert (counts["lists"], counts["records"], counts["journal"]) == (1, 1, 1)

    with SessionLocal() as db:
        assert {r.user_id for r in db.query(TrackerRecord)} == {B}
        assert {r.user_id for r in db.query(JournalEntry)} == {B}


def test_a_default_list_the_service_already_made_is_reused_not_doubled(old):
    made = tracker_lists.default_list(A)  # the service made its own default for this user

    counts = run(old)

    assert counts["lists_merged"] == 1  # "Expenses" joined the one that exists

    with SessionLocal() as db:
        defaults = db.query(TrackerList).filter(TrackerList.user_id == A, TrackerList.is_default.is_(True)).all()
        assert [row.id for row in defaults] == [made["id"]]
        assert db.get(TrackerRecord, "R1").list_id == made["id"]  # its record followed it


def test_a_record_whose_list_is_gone_goes_to_the_default_list(old):
    connection = sqlite3.connect(old)
    connection.execute("UPDATE tracker_records SET list_id = 'deleted-list' WHERE id = 'R1'")
    connection.commit()
    connection.close()

    counts = run(old)

    assert counts["records_without_list"] == 1
    default = tracker_lists.default_list(A)
    with SessionLocal() as db:
        assert db.get(TrackerRecord, "R1").list_id == default["id"]


def test_the_wrong_chat_key_stops_it_and_writes_nothing(old):
    with pytest.raises(crypto.EncryptionConfigError):
        importer.run(url(old), Fernet.generate_key().decode())

    with SessionLocal() as db:
        assert db.query(TrackerRecord).count() == db.query(JournalEntry).count() == 0


def test_a_database_without_the_old_tables_copies_nothing(tmp_path):
    path = tmp_path / "empty.db"
    sqlite3.connect(path).close()

    counts = run(str(path))

    assert set(counts.values()) == {0}


def test_the_copied_data_works_through_the_service(old):
    """What the chat reads afterwards comes from the records service's own code."""

    import tracker_repo

    run(old)

    found = tracker_repo.list_records(A, None, None, None, 10)

    assert found["total"] == 3 and sorted(r["category"] for r in found["items"]) == ["lunch", "squat", "tea"]
    assert tracker_repo.totals(A, date(2026, 12, 1), date(2026, 12, 31), "lunch") == [
        {"category": "lunch", "unit": "Rs", "total": __import__("decimal").Decimal("450"), "count": 1}
    ]


def test_no_text_is_printed(old, capsys, monkeypatch):
    monkeypatch.setenv("CHAT_ENCRYPTION_KEYS", CHAT_KEY)

    assert importer.main(["--source", old]) == 0

    shown = capsys.readouterr().out

    for secret in ("lunch", "Went out in the rain", "Walk", "450", "Expenses"):
        assert secret not in shown
