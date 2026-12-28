"""The download of a user's own data: one ZIP of readable files, sent while it is being made.

It is never on this server's disk, and nothing here logs a text or a file name. Everything is asked for with the
session's user id. A kind of data that could not be read is named in MISSING.txt, so a file with a gap never
looks complete.
"""

import asyncio
import csv
import io
import json
import logging
import re
import zipfile
from datetime import datetime, timezone

import grpc

import chat_client
import ingest_client
import records_client
import records_pb2
from account_data import TABLES
from common.sanitize import strip_hidden_characters

logger = logging.getLogger(__name__)

PAGE = 100
MAX_NAME_CHARS = 80
MAX_FAILED_FILES = 3  # in a row: the storage is down, and each try can take long
_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.IGNORECASE)  # names Windows cannot save

README = """Your InfoMate data, made on {when} (UTC).

account.json          your name, e-mail address, signed-in devices and security history
chats/                every chat, as text to read (.md) and with all details (.json)
facts.json            what InfoMate remembers about you, and facts waiting for your answer
journal.md            your journal, to read; journal_entries.json has all details
tracker_records.csv   your tracker, for a spreadsheet; tracker_records.json and tracker_lists.json have all details
unit_rates.json       the conversions you typed, such as 1 INR = 1.6 Rs
study_cards.json      your flashcards; study_ratings.json has your ratings
spaces.json           your spaces
reminders.json        your reminders; recurring.json has your recurring expenses
documents.json        your documents; the original files are in documents/ where they were kept

If there is a file MISSING.txt, some of your data could not be read: it says what. Try again later.

Not in here: your password and login keys (they are secrets), and what is only worked out from the data above
(the search index and the short summaries the AI uses).
"""


class _Pipe(io.RawIOBase):
    """What the ZIP writer writes to. It cannot go back, so whatever is taken out is final."""

    def __init__(self):
        self._parts = []

    def writable(self):
        return True

    def write(self, data):
        self._parts.append(bytes(data))
        return len(data)

    def take(self) -> bytes:
        data = b"".join(self._parts)
        self._parts.clear()
        return data


class _Names:
    """File names that are safe on every computer, and each used once."""

    def __init__(self):
        self._used = set()

    def of(self, folder: str, wanted: str, ending: str = "") -> str:
        name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]+', "_", strip_hidden_characters(wanted or "")).strip(" .")

        if not ending and "." in name:
            name, _, last = name.rpartition(".")
            ending = "." + last[:10]

        name = name[:MAX_NAME_CHARS].strip(" .") or "untitled"
        name = "_" + name if _RESERVED.match(name) else name
        path, count = f"{folder}{name}{ending}", 1

        while path.casefold() in self._used:
            count += 1
            path = f"{folder}{name} ({count}){ending}"

        self._used.add(path.casefold())
        return path


def _json(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode()


def _cell(value) -> str:
    """A spreadsheet runs a cell that starts like a formula: a leading ' makes it text."""

    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def records_csv(records: list[dict], lists: list[dict]) -> bytes:
    names = {item["id"]: item["name"] for item in lists}
    details = ("sets", "reps", "weight", "weight_unit", "minutes")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["date", "list", "item", "amount", "unit", "ticked", *details, "note"])

    for row in sorted(records, key=lambda one: one["entry_date"]):
        detail = row.get("detail") or {}
        writer.writerow([_cell(value) for value in (
            row["entry_date"], names.get(row.get("list_id"), ""), row["category"], row["amount"], row["unit"],
            "yes" if row.get("done") else "", *(detail.get(name) for name in details), row.get("note"),
        )])

    return ("\ufeff" + out.getvalue()).encode()  # the mark tells Excel that it is UTF-8


def journal_text(entries: list[dict]) -> bytes:
    parts = ["# Journal\n"]

    for entry in sorted(entries, key=lambda one: one["entry_date"]):
        parts.append(f"## {entry['entry_date']} {entry['title']}".rstrip() + "\n")

        if entry.get("mood"):
            parts.append(f"Mood: {entry['mood']} of 5\n")
        if entry.get("tags"):
            parts.append("Tags: " + ", ".join(entry["tags"]) + "\n")

        parts.append(entry["content"] + "\n")

    return "\n".join(parts).encode()


def chat_text(chat: dict, messages: list[dict]) -> bytes:
    parts = [f"# {chat['title']}\n"]

    for message in messages:
        who = "You" if message["role"] == "user" else "InfoMate"
        parts.append(f"**{who}**, {message['created_at']}\n\n{message['content']}\n")

    return "\n".join(parts).encode()


async def check_services(user_id: str) -> None:
    """One small question to each service, so one that is down is said before the download starts."""

    await asyncio.gather(
        chat_client.list_conversations(user_id, 1, None),
        ingest_client.list_documents(user_id),
        records_client.ask("ListSpaces", records_pb2.UserRequest(), user_id),
    )


async def _rows(user_id: str, table: str) -> list[dict]:
    """The user's rows of one table of the records service."""

    rows, after = [], ""

    while True:
        page = await records_client.ask("ExportRows", records_pb2.ExportRowsRequest(table=table, after=after), user_id)
        rows += [json.loads(row) for row in page.rows]
        after = page.next

        if not after:
            break

    for row in rows:
        for name in ("tags", "detail"):  # kept as JSON inside a column
            if isinstance(row.get(name), str):
                row[name] = json.loads(row[name] or "null")

    return rows


async def _pages(ask) -> list[dict]:
    items, cursor = [], None

    while True:
        page = await ask(cursor)
        items += page["items"]
        cursor = page["next_cursor"]

        if not cursor:
            return items


async def _records(user_id: str):
    kept = {}

    for table in TABLES["records"]:
        kept[table] = await _rows(user_id, table)
        yield TABLES["records"][table], _json(kept[table])

    yield "tracker_records.csv", records_csv(kept["tracker_records"], kept["tracker_lists"])
    yield "journal.md", journal_text(kept["journal_entries"])


async def _facts(user_id: str):
    yield "facts.json", _json(await chat_client.list_facts(user_id))


async def _chats(user_id: str):
    names = _Names()

    for chat in await _pages(lambda cursor: chat_client.list_conversations(user_id, PAGE, cursor)):
        try:
            messages = await _pages(lambda cursor: chat_client.list_messages(user_id, chat["id"], PAGE, cursor))
        except chat_client.ChatServiceError as error:
            if error.code == grpc.StatusCode.NOT_FOUND:
                continue  # deleted while the download was being made
            raise

        name = names.of("chats/", f"{str(chat['created_at'] or '')[:10]} {chat['title']}", ".md")
        yield name, chat_text(chat, messages)
        yield name[:-3] + ".json", _json({**chat, "messages": messages})


async def _documents(user_id: str):
    documents = await ingest_client.list_documents(user_id)
    yield "documents.json", _json(documents)
    names = _Names()
    failed = in_a_row = 0

    for document in documents:
        if not document.get("has_original"):
            continue

        try:
            content = await ingest_client.get_file(user_id, document["id"])
        except ingest_client.IngestError as error:
            # "Not found" is a document deleted meanwhile, but also a file the storage could not give
            if error.status == 404 and document["id"] not in {one["id"] for one in await ingest_client.list_documents(user_id)}:
                continue

            failed += 1
            in_a_row += 1

            if in_a_row == MAX_FAILED_FILES:
                raise

            continue

        in_a_row = 0
        yield names.of("documents/", document["filename"]), content

    if failed:
        raise RuntimeError("some original files could not be read")  # named in MISSING.txt


PARTS = (
    ("your journal, tracker, study cards and spaces", _records),
    ("your remembered facts", _facts),
    ("your chats", _chats),
    ("your documents or their original files", _documents),  # last: the files are the largest
)


async def stream(user_id: str, account: dict):
    """The ZIP, piece by piece. `account` is what this service itself knows."""

    now = datetime.now(timezone.utc)
    pipe = _Pipe()
    archive = zipfile.ZipFile(pipe, "w", zipfile.ZIP_DEFLATED)

    async def add(name: str, content: bytes) -> bytes:
        await asyncio.to_thread(archive.writestr, zipfile.ZipInfo(name, now.timetuple()[:6]), content, zipfile.ZIP_DEFLATED)
        return pipe.take()

    yield await add("README.txt", README.format(when=f"{now:%d %B %Y, %H:%M}").encode())
    yield await add("account.json", _json(account))
    missing = []

    for what, read in PARTS:
        try:
            async for name, content in read(user_id):
                yield await add(name, content)
        except Exception as error:  # one service failing must not cost the user the rest
            logger.error("Data download: a part could not be read (%s)", type(error).__name__)
            missing.append(what)

    if missing:
        yield await add("MISSING.txt", (
            "This download is not complete. Some or all of this could not be read:\n\n"
            + "".join(f"- {what}\n" for what in missing) + "\nTry again later.\n"
        ).encode())

    archive.close()
    yield pipe.take()
