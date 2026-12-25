"""A question about the journal, answered only from the journal.

journal_dates reads the question by code; the entries come from SQL (by date)
or the journal's topic search; the model sees nothing else. The list of
entries used is written here, from what was really sent, so it cannot be
made up. With no matching entry there is no model call at all.

The answer is saved with the chat but not put into message search, so what a
deleted entry said does not resurface in other chats.
"""

import asyncio
import logging
import re
from datetime import date

import journal_dates
import journal_repo
import journal_search
import llm
import records_client
import repository
from common.sanitize import clean_for_prompt
from turn import answer as answering
from turn import care, shared
from turn.replay import answer_id_for
from turn.shared import Context, Done, Token, TurnState, _logged

logger = logging.getLogger("turn")

MAX_ENTRIES = 40
MAX_ENTRY_CHARS = 600
MAX_BLOCK_CHARS = 14_000

RECORDS_DOWN_TEXT = (
    "I can't reach your journal just now, so I can't answer that from it. Please try again in a moment."
)
UNAVAILABLE_TEXT = (
    "I couldn't search your journal by topic just now, so I can't say whether "
    "anything matches. Please try again, or ask by date."
)

# Some models write 【J1】 instead of [J1]
_LABEL = re.compile(r"[ \t]*[\[【]\s*(J\d+(?:\s*[,;]\s*J\d+)*)\s*(?:†[^\]】]*)?[\]】]")


def _day_or_none(text: str):
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _read(state: TurnState) -> dict | None:
    # Read by the model (read_tracker) when the code did not recognise the question
    if asked := state.get("journal_asked"):
        start, end = _day_or_none(asked["from"]), _day_or_none(asked["to"])

        if start or end:
            today = journal_dates.local_today(state.get("time_zone") or "")
            start, end = start or end, end or today
        else:
            start = end = None

        return {"from": start, "to": end, "topic": " ".join(asked["topic"].replace('"', " ").split())}

    if state.get("document_ids") or care.looks_at_risk(state["query"]):
        return None

    return journal_dates.read_question(
        state["query"], journal_dates.local_today(state.get("time_zone") or "")
    )


def route_after_cut(state: TurnState) -> str:
    return "journal" if _read(state) else "chat"


def _day(day) -> str:
    return f"{day:%a} {day.day} {day:%b}"


def _scope(asked: dict) -> str:
    start, end = asked["from"], asked["to"]
    parts = []

    if start:
        first = _day(start) if start.year == end.year else f"{_day(start)} {start.year}"
        parts.append(f"{_day(end)} {end.year}" if start == end else f"{first} to {_day(end)} {end.year}")

    if asked["topic"]:
        parts.append(f'about "{asked["topic"]}"')

    return ", ".join(parts) or "your whole journal"


async def _entries(user_id: str, asked: dict, space_id: str = "") -> tuple[list[dict], int]:
    """The matching entries in full (at most MAX_ENTRIES) and how many matched."""

    within = {"space_id": space_id} if space_id else {}

    if asked["topic"]:
        found = await journal_search.search(user_id, asked["topic"], asked["from"], asked["to"], MAX_ENTRIES, **within)
    else:
        found = await asyncio.to_thread(
            journal_repo.list_entries, user_id, "", asked["from"], asked["to"], MAX_ENTRIES, **within
        )

    entries = []

    for item in found["items"][:MAX_ENTRIES]:
        try:
            entries.append(await asyncio.to_thread(journal_repo.get_entry, user_id, item["id"]))
        except journal_repo.EntryNotFound:
            continue  # deleted a moment ago

    return entries, found["matched"]


def _block(entries: list[dict]) -> tuple[str, list[dict]]:
    """The entries as the model sees them, and the ones that fitted."""

    lines, used, size = [], [], 0

    for entry in entries:
        text = " ".join(clean_for_prompt(f"{entry['title']}. {entry['content']}").split())[:MAX_ENTRY_CHARS]
        extra = ""

        if entry.get("mood"):
            extra += f" (mood {entry['mood']}/5)"
        if entry.get("tags"):
            extra += " (tags: " + ", ".join(clean_for_prompt(t) for t in entry["tags"]) + ")"

        line = f"[J{len(used) + 1}] {_day(entry['entry_date'])} {entry['entry_date'].year}{extra}: {text}"

        if used and size + len(line) > MAX_BLOCK_CHARS:
            break

        lines.append(line)
        used.append(entry)
        size += len(line)

    return "<journal_entries>\n" + "\n".join(lines) + "\n</journal_entries>", used


def _labelled(answer: str, used: list[dict]) -> tuple[str, list[int]]:
    """The answer without labels that point at no entry, and the numbers of
    the entries it really cites."""

    cited: list[int] = []

    def keep(match: re.Match) -> str:
        numbers = [int(n) for n in re.findall(r"\d+", match.group(1))]
        real = [n for n in numbers if 1 <= n <= len(used)]
        cited.extend(real)
        return " [" + ", ".join(f"J{n}" for n in real) + "]" if real else ""

    return _LABEL.sub(keep, answer).strip(), cited


def _finish(answer: str, asked: dict, used: list[dict], matched: int) -> str:
    """Labels with no entry behind them go; then which entries were used."""

    answer, cited = _labelled(answer, used)
    numbers = sorted(set(cited)) or range(1, len(used) + 1)
    listed = "\n".join(
        f"- J{n} · {_day(used[n - 1]['entry_date'])} {used[n - 1]['entry_date'].year} · "
        + " ".join((used[n - 1]["title"] or "Untitled").split())
        for n in numbers
    )
    partial = f" Only the newest {len(used)} of {matched} matching entries were read." if matched > len(used) else ""

    return f"{answer}\n\n**Entries used** (searched: {_scope(asked)}){partial}\n{listed}"


@_logged("answer_journal")
async def node_answer_journal(state: TurnState) -> dict:
    """Save the question, find the entries, answer from them and save the answer."""

    write = shared._writer()
    asked = _read(state)
    saved = await answering.node_save_question(state)
    question_id = saved["user_message_id"]
    write(Context([]))

    used: list[dict] = []
    matched = 0
    fixed = ""

    try:
        entries, matched = await _entries(state["user_id"], asked)

        if not entries:
            fixed = (
                f"I found no journal entries (searched: {_scope(asked)}), so I can't answer "
                "that from your journal."
            )
    except journal_search.SearchUnavailable:
        fixed = UNAVAILABLE_TEXT
    except records_client.RecordsUnavailable:
        fixed = RECORDS_DOWN_TEXT

    parts: list[str] = []
    failed = False
    message_id = ""
    text = ""

    async def save() -> str:
        return await asyncio.to_thread(
            repository.add_message, state["conversation_id"], "assistant", text, [],
            answer_id_for(question_id),
        )

    try:
        if fixed:
            parts.append(fixed)
            write(Token(fixed))
        else:
            block, used = _block(entries)

            try:
                async for token in llm.stream_journal(state["query"], block):
                    parts.append(token)
                    write(Token(token))
            except Exception:
                failed = True
                raise
    finally:
        # Also after "stop": what was written is kept
        if not failed and parts:
            text = "".join(parts) if fixed else _finish("".join(parts), asked, used, matched)
            message_id = await asyncio.shield(asyncio.ensure_future(save()))

    logger.info("Journal question answered from %d entries", len(used))
    write(Done(user_message_id=question_id, assistant_message_id=message_id, answer=text))

    return {"user_message_id": question_id, "assistant_message_id": message_id, "answer": text}


async def summarize(
    user_id: str, *, entry_id: str = "", date_from=None, date_to=None, topic: str = "", space_id: str = "",
) -> dict:
    """A short summary of one entry, or of the entries in some dates and on a
    topic (of one space, if given), for the Journal page. Nothing is saved in any chat. It is written
    from those entries only, like an answer in chat. With no matching entry
    the text is empty and the model is not asked.

    {"text", "used": the entries the model read (label order), "matched"}"""

    asked = {"from": date_from, "to": date_to, "topic": " ".join(topic.replace('"', " ").split())}

    if entry_id:
        entries = [await asyncio.to_thread(journal_repo.get_entry, user_id, entry_id)]
        matched = 1
        question = "Summarize this journal entry."
    else:
        entries, matched = await _entries(user_id, asked, space_id)
        question = f"Summarize these journal entries (searched: {_scope(asked)}). Group them by theme or date."

    if not entries:
        return {"text": "", "used": [], "matched": 0}

    block, used = _block(entries)
    parts = [token async for token in llm.stream_journal(question, block)]
    text, _ = _labelled("".join(parts), used)

    logger.info("Journal summary written from %d entries", len(used))
    return {"text": text, "used": used, "matched": matched}
