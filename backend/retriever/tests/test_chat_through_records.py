"""Proof that the chat reaches journal and tracker records only through the records service.

A message is typed, the turn pauses on a card, the user approves, and the record
is in the records service's own database (read here with plain SQLite, as stored).
A later question is answered from the records service. Every call the chat makes
is counted, so the test shows which ones were made and when.
"""

import ast
import pathlib
import sqlite3
from datetime import date
from decimal import Decimal

import pytest

import records_client
import tracker_parse
import turn
from database import SessionLocal
from sqlalchemy import inspect, text
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_save import decide, logged  # noqa: F401
from test_tracker_turn import card_of, done_of, stored, text_of, tracker  # noqa: F401

RETRIEVER = pathlib.Path(__file__).resolve().parent.parent
OLD_MODELS = {"JournalEntry", "TrackerRecord", "TrackerList", "UnitRate"}


@pytest.fixture
def calls(monkeypatch):
    """Every call this service makes to the records service, by name, in order."""

    made: list[str] = []
    real = records_client.call

    def spy(method, request):
        made.append(method)

        return real(method, request)

    monkeypatch.setattr(records_client, "call", spy)

    return made


def raw_rows(records_service, table):
    """What the records service's database holds, read without the service."""

    with sqlite3.connect(records_service, timeout=10) as connection:
        return connection.execute(f"SELECT * FROM {table}").fetchall()


def chat_database_rows(table):
    """Rows in the chat service's own database (0 if it has no such table)."""

    with SessionLocal() as db:
        if table not in inspect(db.get_bind()).get_table_names():
            return 0

        return db.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()


# ---------- message -> confirm -> saved -> asked about later ----------

def test_the_whole_round_trip_goes_through_the_records_service(tracker, calls, records_service):
    # 1. the user types a message: the turn pauses on a card and nothing is saved
    card = logged(tracker[1])

    assert card is not None and threads() == [card.thread_id]
    assert "SaveRecord" not in calls                      # no write was even attempted
    assert raw_rows(records_service, "tracker_records") == []

    # 2. the user confirms: the chat saves it by calling the records service
    assert decide(card.thread_id, [{"index": 0, "approve": True}])["recorded"] == 1

    assert calls.count("SaveRecord") == 1
    rows = raw_rows(records_service, "tracker_records")
    assert len(rows) == 1

    # 3. it is in the records service's database, encrypted, and not in the chat's
    assert all("450" not in str(value) and "lunch" not in str(value) for value in rows[0])
    assert any(str(value).startswith("enc:v1:") for value in rows[0])
    assert chat_database_rows("tracker_records") == 0
    assert chat_database_rows("tracker_lists") == 0

    # 4. asked about later: the exact answer is worked out from the records service
    calls.clear()
    events = ask("How much did I spend on lunch this week?")

    assert "RecordTotals" in calls
    assert text_of(events) == tracker_parse.total_sentence(
        [{"category": "lunch", "unit": "inr", "total": Decimal("450"), "count": 1}], "lunch this week",
    )
    assert card_of(events) is None


def test_a_record_stays_unseen_by_another_user(tracker, calls, records_service):
    card = logged(tracker[1])
    decide(card.thread_id, [{"index": 0, "approve": True}])

    assert [r["category"] for r in stored()] == ["lunch"]
    assert records_client.call  # the same client, another user:

    import tracker_repo

    assert tracker_repo.list_records("someone-else", None, None, None, 50)["items"] == []


def test_declining_the_card_makes_no_save_call(tracker, calls, records_service):
    card = logged(tracker[1])

    decide(card.thread_id, [{"index": 0, "approve": False}])

    assert "SaveRecord" not in calls and raw_rows(records_service, "tracker_records") == []


def test_the_answer_is_not_available_when_the_records_service_is_away(tracker, records_service):
    card = logged(tracker[1])
    decide(card.thread_id, [{"index": 0, "approve": True}])

    real = records_client.ADDRESS
    records_client.configure("127.0.0.1:1")

    try:
        events = ask("How much did I spend on lunch this week?")
    finally:
        records_client.configure(real)

    # nothing is invented from memory: the fixed "records away" text, never a number
    assert turn.tracker.RECORDS_DOWN_TEXT in done_of(events).answer
    assert "450" not in done_of(events).answer


# ---------- the chat service has no way round the contract ----------

def _imports(path: pathlib.Path) -> set[str]:
    found = set()

    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
            found |= {alias.name for alias in node.names} if node.module == "models" else set()

    return found


def _service_modules() -> list[pathlib.Path]:
    return [
        path for path in list(RETRIEVER.glob("*.py")) + list((RETRIEVER / "turn").glob("*.py"))
        if "_pb2" not in path.name
    ]


def test_no_chat_code_uses_the_old_journal_and_tracker_tables():
    users = [
        path.name for path in _service_modules()
        if path.name != "models.py" and _imports(path) & OLD_MODELS
    ]

    assert users == []
    import models

    assert not any(hasattr(models, name) for name in OLD_MODELS)


@pytest.mark.parametrize("name", [
    "journal_repo.py", "tracker_repo.py", "tracker_lists.py", "tracker_rates.py", "tracker_budget.py",
])
def test_the_modules_that_used_to_hold_records_open_no_database(name):
    imported = _imports(RETRIEVER / name)

    assert not imported & {"sqlalchemy", "database", "models"}
    assert "records_client" in imported or "records_pb2" in imported
