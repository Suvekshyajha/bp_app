"""POST /api/account/export: the password, the limit, and what is in the ZIP."""

import csv
import io
import json
import logging
import zipfile

import grpc
import pytest

import account_export
import auth
import chat_client
import models
import rate_limit
import records_client
import records_pb2
from conftest import ChatServiceError, IngestError
from auth import hash_password
from test_change_password import ORIGIN, api, plain_cookies  # noqa: F401  (fixtures)

PASSWORD = "correct-horse-battery"
ROWS = {
    "spaces": [{"id": "s1", "name": "Exams"}],
    "journal_entries": [{"id": "j1", "entry_date": "2026-12-01", "title": "Day", "content": "Went hiking", "mood": "4", "tags": '["fun"]'}],
    "tracker_lists": [{"id": "l1", "name": "Groceries"}],
    "tracker_records": [
        {"id": "r2", "entry_date": "2026-12-02", "list_id": "l1", "category": "=HYPERLINK(1)", "amount": "60", "unit": "Rs", "done": True, "detail": None, "note": None},
        {"id": "r1", "entry_date": "2026-12-01", "list_id": None, "category": "squat", "amount": "1", "unit": "", "done": None, "detail": '{"sets": 3}', "note": "ok"},
    ],
    "unit_rates": [], "recurring": [{"id": "g1", "category": "rent"}], "reminders": [{"id": "m1", "text": "call the bank"}], "study_cards": [{"id": "c1", "question": "Q?"}], "study_ratings": [],
}


@pytest.fixture(autouse=True)
def clean_limiters():
    for limiter in (rate_limit.password_change_limiter, rate_limit.export_limiter, rate_limit.api_ip_limiter):
        limiter._events.clear()


@pytest.fixture
def world(monkeypatch, fake_service, fake_ingest):
    """Every service with a little data; `asked` says for whom."""

    asked = []

    async def ask(method, message, user_id):
        asked.append(user_id)
        if method == "ListSpaces":
            return records_pb2.ListSpacesResponse()
        rows = ROWS[message.table]
        start = int(message.after or 0)  # one row a page
        return records_pb2.ExportRowsResponse(
            rows=[json.dumps(row) for row in rows[start:start + 1]], next=str(start + 1) if start + 1 < len(rows) else "",
        )

    async def list_facts(user_id):
        asked.append(user_id)
        return {"items": [{"content": "Likes tea"}], "proposals": []}

    monkeypatch.setattr(records_client, "ask", ask)
    monkeypatch.setattr(chat_client, "list_facts", list_facts, raising=False)
    chat = {"id": "c", "title": "../../etc/passwd", "created_at": "2026-12-03T10:00:00Z"}
    fake_service.conversations = {"items": [chat, {**chat, "id": "d"}], "next_cursor": None}
    fake_service.messages = {"items": [{"role": "user", "content": "Hello ह", "created_at": "t"}], "next_cursor": None}
    fake_ingest.documents = [
        {"id": "1", "filename": "notes.pdf", "has_original": True}, {"id": "2", "filename": "NOTES.pdf", "has_original": True},
        {"id": "3", "filename": "gone.pdf", "has_original": False},
    ]
    return asked


@pytest.fixture
def alice(api, db):  # noqa: F811
    user = models.User(id="alice", username="Alice", email="alice@example.com", password_hash=hash_password(PASSWORD))
    db.add_all([user, models.User(id="bob", username="Bob", email="bob@example.com", password_hash="x")])
    db.commit()
    api.cookies.set(auth.SESSION_COOKIE_NAME, auth.create_session(db, user.id))
    return user


def ask_for(api, password=PASSWORD):  # noqa: F811
    return api.post("/api/account/export", json={"password": password}, headers={"Origin": ORIGIN})


def opened(answer) -> zipfile.ZipFile:
    assert answer.status_code == 200, answer.text
    archive = zipfile.ZipFile(io.BytesIO(answer.content))
    assert archive.testzip() is None
    return archive


def test_it_needs_a_login(api):  # noqa: F811
    assert ask_for(api).status_code == 401


def test_the_zip_holds_everything(api, alice, world):  # noqa: F811
    answer = ask_for(api)
    archive = opened(answer)
    names = set(archive.namelist())
    read = lambda name: json.loads(archive.read(name))  # noqa: E731

    assert answer.headers["content-type"] == "application/zip" and "no-store" in answer.headers["cache-control"]
    assert "MISSING.txt" not in names
    assert read("account.json")["email"] == "alice@example.com"
    assert read("facts.json")["items"][0]["content"] == "Likes tea"
    assert len(read("tracker_records.json")) == 2 and read("journal_entries.json")[0]["tags"] == ["fun"]
    assert "Went hiking" in archive.read("journal.md").decode()
    assert {"documents/notes.pdf", "documents/NOTES (2).pdf"} <= names and archive.read("documents/notes.pdf") == b"content"
    chats = [name for name in names if name.startswith("chats/") and name.endswith(".md")]
    assert len(chats) == 2 and "Hello ह" in archive.read(chats[0]).decode()
    assert set(world) == {"alice"}


def test_every_listed_file_is_really_in_it(api, alice, world):  # noqa: F811
    from account_data import TABLES

    names = opened(ask_for(api)).namelist()

    for tables in TABLES.values():
        for table, place in tables.items():
            assert place.startswith("- ") or any(name.startswith(place) for name in names), table


def test_no_secret_is_in_it(api, alice, world, db):  # noqa: F811
    archive = opened(ask_for(api))
    text = b"".join(archive.read(name) for name in archive.namelist()).decode()

    assert alice.password_hash not in text and "bob@example.com" not in text
    assert db.query(models.UserSession).first().id not in text


def test_no_name_leaves_the_folder(api, alice, world):  # noqa: F811
    for name in opened(ask_for(api)).namelist():
        assert ".." not in name.split("/") and not name.startswith("/") and "\\" not in name and name.count("/") <= 1


@pytest.mark.parametrize("wanted, safe", [
    ("CON.txt", "_CON.txt"), ("a/b\\c:d.pdf", "a_b_c_d.pdf"), ("", "untitled"), ("...", "untitled"),
    ("x" * 300 + ".pdf", "x" * 80 + ".pdf"), ("in\u202evoice.pdf", "invoice.pdf"),
])
def test_file_names_are_cleaned(wanted, safe):
    assert account_export._Names().of("", wanted) == safe


def test_a_formula_in_the_csv_is_text(api, alice, world):  # noqa: F811
    rows = list(csv.DictReader(io.StringIO(opened(ask_for(api)).read("tracker_records.csv").decode("utf-8-sig"))))

    assert [row["item"] for row in rows] == ["squat", "'=HYPERLINK(1)"]
    assert rows[0]["sets"] == "3" and rows[1]["list"] == "Groceries" and rows[1]["ticked"] == "yes"


def test_a_wrong_password_gives_nothing_and_is_counted(api, alice, world):  # noqa: F811
    for _ in range(rate_limit.PASSWORD_CHANGE_LIMIT):
        assert ask_for(api, "wrong").status_code == 400

    assert ask_for(api).status_code == 429
    assert world == []


def test_two_a_day(api, alice, world):  # noqa: F811
    assert [ask_for(api).status_code for _ in range(3)] == [200, 200, 429]


def test_a_service_that_is_down_is_said_at_once_and_costs_no_try(api, alice, world, fake_ingest):  # noqa: F811
    fake_ingest.error = IngestError(503)
    assert [ask_for(api).status_code for _ in range(3)] == [503] * 3

    fake_ingest.error = None
    assert ask_for(api).status_code == 200


def test_a_part_that_fails_later_is_named(api, alice, world, monkeypatch):  # noqa: F811
    async def broken(user_id):
        raise ChatServiceError(grpc.StatusCode.UNAVAILABLE, "down")

    monkeypatch.setattr(chat_client, "list_facts", broken, raising=False)
    archive = opened(ask_for(api))

    assert "your remembered facts" in archive.read("MISSING.txt").decode()
    assert "documents/notes.pdf" in archive.namelist()


def test_the_log_holds_no_text(api, alice, world, caplog):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    ask_for(api)

    for private in ("Went hiking", "Likes tea", "notes.pdf", PASSWORD, "alice@example.com"):
        assert private not in caplog.text


def test_it_is_in_the_security_history(api, alice, world, db):  # noqa: F811
    ask_for(api)
    assert [event.kind for event in db.query(models.SecurityEvent)] == ["data_downloaded"]


@pytest.mark.parametrize("deleted, status, missing", [(False, 404, True), (True, 404, False), (False, 500, True)])
def test_a_file_that_cannot_be_read_is_told_and_the_others_still_come(api, alice, world, fake_ingest, monkeypatch, deleted, status, missing):  # noqa: F811
    async def get_file(user_id, document_id):
        if document_id == "1":
            if deleted:
                fake_ingest.documents = [one for one in fake_ingest.documents if one["id"] != "1"]
            raise IngestError(status, "no")
        return b"content"

    monkeypatch.setattr(account_export.ingest_client, "get_file", get_file)
    names = opened(ask_for(api)).namelist()

    assert "documents/NOTES.pdf" in names and "documents/notes.pdf" not in names
    assert ("MISSING.txt" in names) is missing
