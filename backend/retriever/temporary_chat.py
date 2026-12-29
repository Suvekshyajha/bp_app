"""Temporary chat: answers that leave nothing behind.

A module of its own instead of a flag in every graph node, so a step added to the ordinary turn later cannot start
saving temporary chats. It only reads: the ticked documents, and what was said earlier in this same chat. No memories,
facts, trackers, journal, web search, title or summary. A test checks its imports and that no table and no search
point changes.

What was said is kept in this process's memory only (never in Redis or a file: it is readable text), for an hour after
the last message, or until the chat is closed or the service restarts. It never comes from the browser, which could
then invent the assistant's words.
"""

import asyncio
import logging
import re
from collections import OrderedDict
from dataclasses import dataclass, field

import citations
from common.sanitize import find_injection
from llm import stream_response
from turn import care, guard, rewrite, search
from turn.answer import false_claim
from turn.shared import Context, Done, Token

logger = logging.getLogger("temporary_chat")

KEEP_SECONDS = 3600  # after the last message
MAX_MESSAGES = 20  # of one chat; the oldest go first
MAX_CHATS = 200  # of everyone together
MAX_CHATS_PER_USER = 5  # so nobody pushes out the chats of others
MAX_KEPT_CHARS = 8000  # of one message

NOT_SAVED = (
    "Nothing is saved in a temporary chat, so I did not add this to your tracker or journal. "
    "Use an ordinary chat, or the Tracker or Journal page."
)
NOTE = "Note: nothing was saved or changed. This is a temporary chat."

# A message that asks for something to be kept. Code decides, so the model never claims that it did it
_NUMBER_RECORD = re.compile(
    r"^(?:i(?:['’]ve| have)? )?(?:just )?(?:spent|paid|bought|earned|ran|walked|jogged|cycled|swam)\b.*\d", re.IGNORECASE)
_SAVE_COMMAND = re.compile(
    r"^(?:please )?(?:add|log|record|save|write|put|track)\b.*\b(?:to|in|into|on) (?:my\b.*\b(?:list|journal|tracker|expenses?)|(?:the )?(?:journal|tracker|expenses))\b",
    re.IGNORECASE)
MAX_RECORD_CHARS = 200


@dataclass
class _Chat:
    turns: list[tuple[str, str, str]] = field(default_factory=list)  # question id, question, answer
    timer: asyncio.TimerHandle | None = None


_chats: OrderedDict[tuple[str, str], _Chat] = OrderedDict()  # (user, chat); the longest unused first


def _drop(key: tuple[str, str]) -> None:
    chat = _chats.pop(key, None)

    if chat:
        chat.turns.clear()

        if chat.timer:
            chat.timer.cancel()


def forget(user_id: str, conversation_id: str | None = None) -> None:
    """One chat of the user, or all of them. An answer still being written is not kept afterwards."""

    for key in [key for key in _chats if key[0] == user_id and conversation_id in (None, key[1])]:
        _drop(key)


def _open(user_id: str, conversation_id: str) -> _Chat:
    key = (user_id, conversation_id)
    chat = _chats.setdefault(key, _Chat())
    _chats.move_to_end(key)

    if chat.timer:
        chat.timer.cancel()

    chat.timer = asyncio.get_running_loop().call_later(KEEP_SECONDS, _drop, key)
    own = [one for one in _chats if one[0] == user_id]

    for old in own[:-MAX_CHATS_PER_USER]:
        _drop(old)

    while len(_chats) > MAX_CHATS:
        _drop(next(iter(_chats)))

    return chat


def _asks_to_save(query: str) -> bool:
    text = " ".join(query.split())

    return len(text) <= MAX_RECORD_CHARS and not text.endswith("?") and bool(_NUMBER_RECORD.match(text) or _SAVE_COMMAND.match(text))


async def _excerpts(user_id: str, query: str, history: list[dict], document_ids: list[str]) -> list[dict]:
    if not document_ids:
        return []

    # "and the second one?" finds nothing by itself
    wanted = await rewrite._rewrite(query, history) if history else query

    return await search._retrieve_documents(
        await search._embed(wanted), user_id, document_ids, search.DOCUMENT_CONTEXT_LIMIT, query=wanted)


async def run(user_id: str, conversation_id: str, query: str, user_message_id: str = "", document_ids=()):
    """Yield Context, then Token (many), then Done, like turn.run_turn. Raises DocumentNotFound or DocumentNotReady."""

    document_ids = list(document_ids)

    if document_ids:
        await search._check_documents(user_id, document_ids)

    fixed = ""

    if find_injection(query) is not None:
        logger.warning("Question refused: it looks like a prompt injection")
        fixed = care._with_helplines(guard.SAFETY_TEXT) if care.looks_at_risk(query) else guard.REFUSAL_TEXT
    elif not document_ids and _asks_to_save(query):
        fixed = NOT_SAVED

    if fixed:
        yield Context([])
        yield Token(fixed)
        yield Done(user_message_id=user_message_id, assistant_message_id="", answer=fixed)
        return

    chat = _open(user_id, conversation_id)

    # The same question again (the connection dropped before its answer arrived): it and what followed are replaced
    ids = [one[0] for one in chat.turns]

    if user_message_id and user_message_id in ids:
        del chat.turns[ids.index(user_message_id):]

    history = [
        {"role": role, "content": text}
        for _, question, answer in chat.turns for role, text in (("user", question), ("assistant", answer))
    ]
    found, assessed = await asyncio.gather(
        _excerpts(user_id, query, history, document_ids),
        care.node_assess_care({"query": query, "history": history}),
    )
    level = assessed["care_level"]
    yield Context(found)

    extra = {}

    if found:
        extra["documents"] = found
    if document_ids:
        extra["documents_chosen"] = True
        if not found:
            extra["no_document_match"] = True
    if level != "normal":
        extra["care_level"] = level

    parts: list[str] = []
    failed = False
    tokens = stream_response(query, [], history, **extra)

    try:
        async for text in tokens:
            parts.append(text)
            yield Token(text)

        if level == "normal" and false_claim("".join(parts)):
            parts.append(f"\n\n{NOTE}")
            yield Token(parts[-1])

    except Exception as error:
        failed = True

        if level != "risk":
            raise

        # Someone at risk must not be left with only an error
        logger.warning("Answer failed (%s); sending the fixed reply", type(error).__name__)
        parts.append(("\n\n" if parts else "") + care._with_helplines(care.RISK_FALLBACK_TEXT))
        yield Token(parts[-1])

    finally:
        await tokens.aclose()
        answer = "".join(parts)

        # Also when the user pressed stop. `chat` is no longer in _chats when it was closed meanwhile, and goes with
        # this call; it is never put back
        if answer and not failed and _chats.get((user_id, conversation_id)) is chat:
            chat.turns.append((user_message_id, query[:MAX_KEPT_CHARS], answer[:MAX_KEPT_CHARS]))
            del chat.turns[:-(MAX_MESSAGES // 2)]

    if not failed and level == "risk" and care.CRISIS_HELPLINE_TEXT:
        extra_text = f"\n\n{care.CRISIS_HELPLINE_TEXT}"
        answer += extra_text
        yield Token(extra_text)

    if found:
        answer, removed = citations.remove_unreal(citations.square(answer, len(found)), len(found))

        if removed:
            logger.warning("Removed %d citation(s) that pointed at no excerpt", removed)

    yield Done(user_message_id=user_message_id, assistant_message_id="", answer=answer)
