"""Everything that reads or writes SQLite for the chat service.

These functions are plain synchronous code, each with its own short-lived
session. Callers that run inside the event loop call them with
`asyncio.to_thread(...)` so the loop is never blocked.
"""

import base64
import json
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, or_, tuple_
from sqlalchemy.exc import IntegrityError

import facts_repo
import journal_repo
from database import SessionLocal
from models import Conversation, Message


# Most messages of THIS chat read for each question.
# How many reach the model is decided in llm.py by the prompt budget.
HISTORY_MAX_MESSAGES = 20


class ConversationNotFound(Exception):
    """The chat does not exist, or belongs to someone else (same answer)."""


class InvalidCursor(ValueError):
    """The page token could not be read."""


# ---------- Page tokens ----------
#
# A page token is a bookmark: "continue after this row". It holds the time and
# id of the last row of the page, packed into an opaque string. The next
# request asks for rows after that bookmark, so rows added in the meantime
# never shift the pages (page numbers and offsets would).

def encode_cursor(moment: datetime, row_id: str) -> str:
    raw = json.dumps([moment.isoformat(), row_id])
    return base64.urlsafe_b64encode(raw.encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        moment_text, row_id = json.loads(
            base64.urlsafe_b64decode(cursor.encode())
        )
        moment = datetime.fromisoformat(moment_text)

        # SQLite keeps UTC times without a timezone label
        if moment.tzinfo is not None:
            moment = moment.astimezone(timezone.utc).replace(tzinfo=None)

        return moment, str(row_id)

    except (ValueError, TypeError):
        raise InvalidCursor("Invalid cursor.")


# ---------- Writing a turn ----------

TITLE_CHARS = 40
_NUMBERED = re.compile(r"^(.*) \((\d+)\)$", re.DOTALL)


def base_title(title: str) -> str:
    """The title without a trailing " (n)": "A (2)" -> "A"."""

    match = _NUMBERED.match(title)
    return match.group(1) if match else title


def unique_title(db, user_id: str, wanted: str) -> str:
    """`wanted`, or `wanted (n)` when this user already has that title.

    No two of a user's chats share a title, ignoring capitals: a new chat that
    starts with the same words, or one continued from a full chat, is numbered
    ("abc" -> "abc (2)" -> "abc (3)").

    Titles are encrypted, so SQL cannot compare them: the user's titles are
    decrypted here. n is one more than the highest number in use, so a number
    freed by a deleted chat is not reused. Two first messages arriving at the
    same moment can get the same number: a title is a label, not a key.
    """

    highest = 0

    for (title,) in db.query(Conversation.title).filter(Conversation.user_id == user_id):
        if (title or "").casefold() == wanted.casefold():
            highest = max(highest, 1)
            continue

        match = _NUMBERED.match(title or "")

        if match and match.group(1).casefold() == wanted.casefold():
            highest = max(highest, int(match.group(2)))

    return wanted if highest == 0 else f"{wanted} ({highest + 1})"


def get_or_create_conversation(
    user_id: str,
    conversation_id: str,
    first_query: str,
    space_id: str = "",
) -> bool:
    """Make sure the chat exists. False if it belongs to another user.
    `space_id` is for a chat made now; one that exists keeps its own."""

    with SessionLocal() as db:
        conversation = db.get(Conversation, conversation_id)

        if conversation:
            return conversation.user_id == user_id

        db.add(Conversation(
            id=conversation_id,
            user_id=user_id,
            title=unique_title(db, user_id, " ".join(first_query.split())[:TITLE_CHARS]),
            space_id=space_id or None,
        ))

        try:
            db.commit()
            return True

        except IntegrityError:
            # Two first messages arrived at once and the other one won
            db.rollback()
            conversation = db.get(Conversation, conversation_id)
            return conversation is not None and conversation.user_id == user_id


def conversation_space(user_id: str, conversation_id: str) -> str | None:
    """The space the chat is in ("" = none), or None when it is missing or not the user's."""

    with SessionLocal() as db:
        row = (
            db.query(Conversation.space_id)
            .filter(Conversation.id == conversation_id, Conversation.user_id == user_id)
            .first()
        )

        return None if row is None else row.space_id or ""


def set_conversation_space(user_id: str, conversation_id: str, space_id: str) -> bool:
    """False when the chat is missing or not the user's. Only the row: see chat_spaces.py."""

    with SessionLocal() as db:
        changed = (
            db.query(Conversation)
            .filter(Conversation.id == conversation_id, Conversation.user_id == user_id)
            .update({Conversation.space_id: space_id or None}, synchronize_session=False)
        )
        db.commit()

        return changed > 0


def clear_space(user_id: str, space_id: str) -> None:
    with SessionLocal() as db:
        db.query(Conversation).filter(
            Conversation.user_id == user_id, Conversation.space_id == space_id
        ).update({Conversation.space_id: None}, synchronize_session=False)
        db.commit()


def title_state(user_id: str, conversation_id: str) -> tuple[str, list[str]] | None:
    """(title, the user's messages oldest first) while the chat still carries
    its first message as its title, else None. A continued chat is never
    renamed."""

    with SessionLocal() as db:
        conversation = db.get(Conversation, conversation_id)

        if conversation is None or conversation.user_id != user_id or conversation.continued_from:
            return None

        questions = [
            row.content
            for row in db.query(Message)
            .filter(Message.conversation_id == conversation_id, Message.role == "user", _REMEMBERED)
            .order_by(Message.created_at, Message.id)
        ]
        title = conversation.title or ""

    first = " ".join(questions[0].split())[:TITLE_CHARS] if questions else ""

    return (title, questions) if title and base_title(title) == base_title(first) else None


def rename_conversation(user_id: str, conversation_id: str, old: str, wanted: str) -> None:
    """Give the chat a new title, numbered if taken, unless it changed meanwhile."""

    with SessionLocal() as db:
        conversation = db.get(Conversation, conversation_id)

        if conversation is None or conversation.user_id != user_id or conversation.title != old:
            return

        conversation.title = unique_title(db, user_id, wanted)
        db.commit()


# SQL condition: the message has not been forgotten
_REMEMBERED = or_(Message.forgotten.is_(None), Message.forgotten.is_(False))


def load_chat_history(conversation_id: str) -> list[dict]:
    """The latest messages of one chat, oldest first, ready for the LLM.
    Forgotten messages are left out.

    Call it BEFORE the new question is saved, so the question is not
    sent twice.
    """

    with SessionLocal() as db:
        rows = (
            db.query(Message)
            .filter(Message.conversation_id == conversation_id, _REMEMBERED)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(HISTORY_MAX_MESSAGES)
            .all()
        )

    # rows are newest first; the chat is read oldest first
    return [
        {"role": row.role, "content": row.content}
        for row in reversed(rows)
    ]


def add_message(
    conversation_id: str,
    role: str,
    content: str,
    context: list[dict] | None = None,
    message_id: str | None = None,
    attachments: list[dict] | None = None,
) -> str:
    """Save a message. `attachments` are the documents sent with a question
    ([{"document_id", "filename"}]), shown with it in the chat.
 `context` is the list of related past messages an
    answer was written with, kept so the chat can show them again later.

    `message_id` lets the caller choose the id (the browser does this for the
    questions it sends, so both sides know the same id).

    Saving the same id twice into the same chat is safe: the first copy is
    kept and the id is returned again (this is what makes a repeated request
    harmless). An id that belongs to a different chat or role is an error.
    """

    message_id = message_id or str(uuid.uuid4())

    with SessionLocal() as db:
        db.add(Message(
            id=message_id,
            conversation_id=conversation_id,
            role=role,
            content=content,
            context=json.dumps(context) if context else None,
            attachments=json.dumps(attachments) if attachments else None,
        ))

        try:
            db.commit()

        except IntegrityError:
            db.rollback()
            existing = db.get(Message, message_id)

            if (
                existing is None
                or existing.conversation_id != conversation_id
                or existing.role != role
            ):
                raise

    return message_id


def get_turn_state(
    user_id: str,
    conversation_id: str,
    message_id: str,
) -> dict | None:
    """What is already saved for a question the browser sent before.

    Returns None if this user message is not in the chat. Otherwise:
        {"query": the saved question,
         "answer": {"id", "content", "context"} or None}
    where "answer" is the assistant message that comes right after it.
    Raises ConversationNotFound if the chat is not this user's.
    """

    with SessionLocal() as db:
        owned = (
            db.query(Conversation.id)
            .filter(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
            .first()
        )

        if not owned:
            raise ConversationNotFound(conversation_id)

        question = (
            db.query(Message)
            .filter(
                Message.id == message_id,
                Message.conversation_id == conversation_id,
                Message.role == "user",
            )
            .first()
        )

        if question is None:
            return None

        reply = (
            db.query(Message)
            .filter(
                Message.conversation_id == conversation_id,
                tuple_(Message.created_at, Message.id)
                > tuple_(question.created_at, question.id),
            )
            .order_by(Message.created_at.asc(), Message.id.asc())
            .first()
        )

        answer = None

        if reply is not None and reply.role == "assistant":
            answer = {
                "id": reply.id,
                "content": reply.content,
                "context": _without_forgotten(db, parse_context(reply.context)),
            }

        return {"query": question.content, "answer": answer}

def message_ids_from(
    user_id: str,
    conversation_id: str,
    message_id: str,
) -> list[str]:
    """The ids of this message and every message after it in the chat.

    Returns [] if the message is not in this chat (nothing to delete).
    Raises ConversationNotFound if the chat is not this user's.
    """

    with SessionLocal() as db:
        owned = (
            db.query(Conversation.id)
            .filter(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
            .first()
        )

        if not owned:
            raise ConversationNotFound(conversation_id)

        target = (
            db.query(Message)
            .filter(
                Message.id == message_id,
                Message.conversation_id == conversation_id,
            )
            .first()
        )

        if target is None:
            return []

        rows = (
            db.query(Message.id)
            .filter(
                Message.conversation_id == conversation_id,
                tuple_(Message.created_at, Message.id)
                >= tuple_(target.created_at, target.id),
            )
            .all()
        )

        return [row.id for row in rows]


def _drop_journal(user_id: str | None, conversation_id: str, message_ids: list[str]) -> None:
    """Journal entries approved from these messages live in the records service:
    remove them there first, so a failure leaves everything as it was and the
    same request can be sent again. Entries the user changed since stay."""

    if not message_ids:
        return

    if user_id is None:
        with SessionLocal() as db:
            conversation = db.get(Conversation, conversation_id)
            user_id = conversation.user_id if conversation else None

    if user_id:
        journal_repo.drop_for_messages(user_id, list(message_ids))


def delete_messages(conversation_id: str, message_ids: list[str]) -> None:
    """Delete these messages of one chat. (The search index is cleaned
    separately, see qdrant_store.)"""

    if not message_ids:
        return

    _drop_journal(None, conversation_id, message_ids)

    with SessionLocal() as db:
        _invalidate_summary(db, conversation_id, message_ids)
        # Facts taken only from these messages go with them
        facts_repo.drop_sources(db, message_ids)
        db.query(Message).filter(
            Message.conversation_id == conversation_id,
            Message.id.in_(message_ids),
        ).delete(synchronize_session=False)
        db.commit()

def conversation_exists(conversation_id: str) -> bool:
    with SessionLocal() as db:
        return db.get(Conversation, conversation_id) is not None


def delete_conversation(user_id: str, conversation_id: str) -> None:
    """Delete one of the user's chats and all its messages, including the
    copies of them saved as sources of answers in the user's other chats.

    Raises ConversationNotFound if there is no such chat for this user.
    (The search index is cleaned separately, see qdrant_store.)
    """

    with SessionLocal() as db:
        conversation = db.get(Conversation, conversation_id)

        if conversation is None or conversation.user_id != user_id:
            raise ConversationNotFound(conversation_id)

        deleted = {
            row.id for row in
            db.query(Message.id).filter(Message.conversation_id == conversation_id)
        }

        _drop_journal(user_id, conversation_id, list(deleted))
        facts_repo.drop_sources(db, list(deleted))
        _unlink_continuations(db, conversation)

        # The relationship cascades: the messages go with the chat
        db.delete(conversation)
        _erase_sources(db, user_id, deleted)
        db.commit()


def conversation_message_ids(user_id: str, conversation_id: str) -> list[str]:
    """Every message id of one of the user's chats ([] if it is not theirs)."""

    with SessionLocal() as db:
        return [
            row.id
            for row in db.query(Message.id)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .filter(
                Message.conversation_id == conversation_id,
                Conversation.user_id == user_id,
            )
        ]


def _erase_sources(db, user_id: str, message_ids: set[str]) -> None:
    """Remove copies of these messages from the saved sources of the user's
    answers. Unlike _without_forgotten this is permanent."""

    if not message_ids:
        return

    answers = (
        db.query(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .filter(Conversation.user_id == user_id, Message.context.isnot(None))
    )

    for answer in answers:
        context = parse_context(answer.context)
        kept = [
            item for item in context
            if not (isinstance(item, dict) and item.get("id") in message_ids)
        ]

        if len(kept) != len(context):
            answer.context = json.dumps(kept) if kept else None


DELETED_DOCUMENT = "Deleted document"


def erase_document(user_id: str, document_id: str) -> int:
    """Remove a deleted document's excerpts and file name from the user's
    saved answers and questions. Returns how many messages changed.

    Each entry keeps its place and document id: the [C1] labels in an answer
    point at positions in this list.
    """

    changed = 0

    with SessionLocal() as db:
        rows = (
            db.query(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .filter(
                Conversation.user_id == user_id,
                or_(Message.context.isnot(None), Message.attachments.isnot(None)),
            )
        )

        for message in rows:
            touched = False

            for field, blank in (
                ("context", {"content": "This document was deleted.", "section_title": None, "page": None}),
                ("attachments", {}),
            ):
                items = parse_context(getattr(message, field))
                hits = [
                    item for item in items
                    if isinstance(item, dict) and item.get("document_id") == document_id
                ]

                for item in hits:
                    item.update(blank, filename=DELETED_DOCUMENT)

                if hits:
                    setattr(message, field, json.dumps(items))
                    touched = True

            changed += touched

        db.commit()

    return changed


# ---------- F-06: only messages that still exist ----------

def usable_ids(message_ids: list[str]) -> set[str]:
    """Which of these messages exist and are not forgotten. The search index
    can hold a point whose message was deleted while it was being indexed."""

    if not message_ids:
        return set()

    with SessionLocal() as db:
        rows = (
            db.query(Message.id)
            .filter(Message.id.in_(message_ids), _REMEMBERED)
            .all()
        )

    return {row.id for row in rows}


def owns_conversation(user_id: str, conversation_id: str) -> bool:
    with SessionLocal() as db:
        conversation = db.get(Conversation, conversation_id)

        return conversation is not None and conversation.user_id == user_id


def parse_context(raw: str | None) -> list[dict]:
    """The saved related messages of an answer. Bad or missing data gives []."""

    if not raw:
        return []

    try:
        value = json.loads(raw)
    except ValueError:
        return []

    return value if isinstance(value, list) else []


# ---------- Forgetting ----------

def exchange_of(user_id: str, conversation_id: str, message_id: str) -> list[dict]:
    """A question and the answer right after it (if it has one).

    [] if there is no such question in the chat. Raises ConversationNotFound if
    the chat is not this user's.
    """

    if not owns_conversation(user_id, conversation_id):
        raise ConversationNotFound(conversation_id)

    with SessionLocal() as db:
        question = (
            db.query(Message)
            .filter(
                Message.id == message_id,
                Message.conversation_id == conversation_id,
                Message.role == "user",
            )
            .first()
        )

        if question is None:
            return []

        reply = (
            db.query(Message)
            .filter(
                Message.conversation_id == conversation_id,
                tuple_(Message.created_at, Message.id)
                > tuple_(question.created_at, question.id),
            )
            .order_by(Message.created_at.asc(), Message.id.asc())
            .first()
        )

        rows = [question]

        if reply is not None and reply.role == "assistant":
            rows.append(reply)

        return [
            {
                "id": row.id,
                "role": row.role,
                "content": row.content,
                "created_at": row.created_at,
            }
            for row in rows
        ]


def set_forgotten(conversation_id: str, message_ids: list[str], forgotten: bool) -> None:
    if forgotten:
        _drop_journal(None, conversation_id, message_ids)

    with SessionLocal() as db:
        # Forgotten text must not live on in the summary; text remembered
        # again was left out of it, so the summary is rebuilt either way
        _invalidate_summary(db, conversation_id, message_ids)

        if forgotten:
            # Facts taken only from forgotten messages are deleted. They are
            # not brought back by "remember again".
            facts_repo.drop_sources(db, message_ids)

        db.query(Message).filter(
            Message.conversation_id == conversation_id,
            Message.id.in_(message_ids),
        ).update({Message.forgotten: forgotten}, synchronize_session=False)
        db.commit()


def forgotten_ids(message_ids: list[str]) -> set[str]:
    """Which of these messages have been forgotten."""

    if not message_ids:
        return set()

    with SessionLocal() as db:
        return _forgotten_among(db, message_ids)


def _forgotten_among(db, message_ids: list[str]) -> set[str]:
    rows = (
        db.query(Message.id)
        .filter(Message.id.in_(message_ids), Message.forgotten.is_(True))
        .all()
    )

    return {row.id for row in rows}


def _source_ids(context: list[dict]) -> list[str]:
    return [item["id"] for item in context if isinstance(item, dict) and item.get("id")]


def _without(context: list[dict], hidden: set[str]) -> list[dict]:
    return [
        item for item in context
        if not (isinstance(item, dict) and item.get("id") in hidden)
    ]


def _without_forgotten(db, context: list[dict]) -> list[dict]:
    """Saved sources minus the forgotten messages. Filtered when read, not
    erased, so remembering a message brings its copies back."""

    ids = _source_ids(context)

    return _without(context, _forgotten_among(db, ids)) if ids else context


# ---------- What is remembered ----------

def _memory(db, question: Message, conversation: Conversation) -> dict:
    reply = (
        db.query(Message)
        .filter(
            Message.conversation_id == question.conversation_id,
            tuple_(Message.created_at, Message.id)
            > tuple_(question.created_at, question.id),
        )
        .order_by(Message.created_at.asc(), Message.id.asc())
        .first()
    )

    return {
        "conversation_id": conversation.id,
        "conversation_title": conversation.title or "",
        "message_id": question.id,
        "question": question.content,
        "answer": (
            reply.content if reply is not None and reply.role == "assistant" else ""
        ),
        "created_at": question.created_at,
        "forgotten": bool(question.forgotten),
    }


def _questions_of(db, user_id: str):
    return (
        db.query(Message, Conversation)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .filter(Conversation.user_id == user_id, Message.role == "user")
    )


def list_memories(
    user_id: str,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict], str | None]:
    """The user's questions from all chats, newest first, with their answers.
    Forgotten ones are included, so they can be remembered again."""

    with SessionLocal() as db:
        query = _questions_of(db, user_id)

        if cursor:
            cursor_time, cursor_id = decode_cursor(cursor)

            query = query.filter(
                tuple_(Message.created_at, Message.id)
                < tuple_(cursor_time, cursor_id)
            )

        rows = (
            query
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit + 1)
            .all()
        )

        has_more = len(rows) > limit
        items = [_memory(db, message, chat) for message, chat in rows[:limit]]

    next_cursor = (
        encode_cursor(items[-1]["created_at"], items[-1]["message_id"])
        if has_more
        else None
    )

    return items, next_cursor


def memories_for(user_id: str, message_ids: list[str]) -> list[dict]:
    """The memories these messages belong to, in the order given. An answer
    counts for the question before it. Ids that are not the user's are skipped."""

    found: dict[str, dict] = {}

    with SessionLocal() as db:
        for message_id in message_ids:
            hit = db.get(Message, message_id)

            if hit is None:
                continue

            query = _questions_of(db, user_id).filter(
                Message.conversation_id == hit.conversation_id
            )

            if hit.role == "user":
                query = query.filter(Message.id == hit.id)
            else:
                query = query.filter(
                    tuple_(Message.created_at, Message.id)
                    < tuple_(hit.created_at, hit.id)
                ).order_by(Message.created_at.desc(), Message.id.desc())

            row = query.first()

            if row is not None and row[0].id not in found:
                found[row[0].id] = _memory(db, row[0], row[1])

    return list(found.values())


# ---------- Reading history ----------

def list_conversations(
    user_id: str,
    limit: int,
    cursor: str | None,
    space_id: str = "",
) -> tuple[list[dict], str | None]:
    """The user's chats (or those of one space), most recently active first, one page at a time."""

    with SessionLocal() as db:
        # When was each of this user's chats last used?
        last_message = (
            db.query(
                Message.conversation_id,
                func.max(Message.created_at).label("last_at"),
            )
            .filter(
                Message.conversation_id.in_(
                    db.query(Conversation.id).filter(
                        Conversation.user_id == user_id
                    )
                )
            )
            .group_by(Message.conversation_id)
            .subquery()
        )

        # A chat with no messages yet counts as used when it was created
        activity = func.coalesce(last_message.c.last_at, Conversation.created_at)

        query = (
            db.query(Conversation, activity.label("activity"))
            .outerjoin(
                last_message,
                last_message.c.conversation_id == Conversation.id,
            )
            .filter(Conversation.user_id == user_id)
        )

        if space_id:
            query = query.filter(Conversation.space_id == space_id)

        if cursor:
            cursor_time, cursor_id = decode_cursor(cursor)

            query = query.filter(
                tuple_(activity, Conversation.id) < tuple_(cursor_time, cursor_id)
            )

        # One extra row tells us whether another page exists
        rows = (
            query
            .order_by(activity.desc(), Conversation.id.desc())
            .limit(limit + 1)
            .all()
        )

        has_more = len(rows) > limit
        rows = rows[:limit]

        items = [
            {
                "id": row.Conversation.id,
                "title": row.Conversation.title or "",
                "created_at": row.Conversation.created_at,
                "updated_at": row.activity,
                "continued_from": row.Conversation.continued_from or "",
                "continued_to": row.Conversation.continued_to or "",
                "space_id": row.Conversation.space_id or "",
            }
            for row in rows
        ]

    next_cursor = (
        encode_cursor(items[-1]["updated_at"], items[-1]["id"])
        if has_more
        else None
    )

    return items, next_cursor


MAX_CARDS_PER_MESSAGE = 5


def add_card(message_id: str, card: dict) -> None:
    """Keep a budget card with an assistant message, as it is now. A card for
    a list the message already has one for replaces it. Nothing happens when
    the message does not exist."""

    with SessionLocal() as db:
        row = db.get(Message, message_id)

        if row is None or row.role != "assistant":
            return

        cards = [c for c in parse_context(row.cards) if c.get("list_id") != card.get("list_id")]
        row.cards = json.dumps((cards + [card])[-MAX_CARDS_PER_MESSAGE:])
        db.commit()


def list_messages(
    user_id: str,
    conversation_id: str,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict], str | None]:
    """One page of a chat, newest page first.

    Without a cursor you get the latest messages. The next cursor leads to
    the OLDER ones. Inside a page the messages are in reading order.
    """

    with SessionLocal() as db:
        owned = (
            db.query(Conversation.id)
            .filter(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
            .first()
        )

        # Same answer for "does not exist" and "belongs to someone else"
        if not owned:
            raise ConversationNotFound(conversation_id)

        query = db.query(Message).filter(Message.conversation_id == conversation_id)

        if cursor:
            cursor_time, cursor_id = decode_cursor(cursor)

            query = query.filter(
                tuple_(Message.created_at, Message.id)
                < tuple_(cursor_time, cursor_id)
            )

        rows = (
            query
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit + 1)
            .all()
        )

        has_more = len(rows) > limit
        rows = rows[:limit]

        # The forgotten sources of the WHOLE page in one query: one per answer
        # ran past the time limit against a distant database
        contexts = [parse_context(row.context) for row in rows]
        ids = [i for context in contexts for i in _source_ids(context)]
        hidden = _forgotten_among(db, ids) if ids else set()

        items = [
            {
                "id": row.id,
                "role": row.role,
                "content": row.content,
                "created_at": row.created_at,
                "context": _without(context, hidden),
                "forgotten": bool(row.forgotten),
                "attachments": parse_context(row.attachments),
                "cards": parse_context(row.cards),
            }
            for row, context in zip(rows, contexts)
        ]

    next_cursor = (
        encode_cursor(items[-1]["created_at"], items[-1]["id"])
        if has_more
        else None
    )

    items.reverse()  # oldest first, the order the chat is read in

    return items, next_cursor


# ---------- Rolling chat summary ----------

def _summary_marker(db, conversation: Conversation) -> Message | None:
    if not conversation.summary_until:
        return None

    return db.get(Message, conversation.summary_until)


def _reset_summary(conversation: Conversation) -> None:
    conversation.summary = None
    conversation.summary_until = None
    conversation.summary_version = (conversation.summary_version or 0) + 1


def _invalidate_summary(db, conversation_id: str, message_ids: list[str]) -> None:
    """Drop the summary if any of these messages is inside the part it covers.

    Called in the same session as the delete or forget, before the change,
    and committed with it. The version always goes up, so a summary being
    written in the background (which may include these messages) is refused.
    """

    conversation = db.get(Conversation, conversation_id)

    if conversation is None:
        return

    # The new chat that continues this one may carry these messages in its
    # summary: clear it now (never stale); summary.refresh_carried rebuilds it
    _clear_carried(db, conversation)

    marker = _summary_marker(db, conversation)

    if not conversation.summary_until or marker is None or marker.id in message_ids:
        _reset_summary(conversation)
        return

    covered = (
        db.query(Message.id)
        .filter(
            Message.conversation_id == conversation_id,
            Message.id.in_(message_ids),
            tuple_(Message.created_at, Message.id)
            <= tuple_(marker.created_at, marker.id),
        )
        .first()
    )

    if covered is not None:
        _reset_summary(conversation)
    else:
        conversation.summary_version = (conversation.summary_version or 0) + 1


def _after_summary(db, conversation_id: str, marker: Message | None):
    """Remembered messages of the chat that the summary does not cover."""

    query = db.query(Message).filter(
        Message.conversation_id == conversation_id, _REMEMBERED
    )

    if marker is not None:
        query = query.filter(
            tuple_(Message.created_at, Message.id)
            > tuple_(marker.created_at, marker.id)
        )

    return query


def load_history_with_summary(conversation_id: str) -> tuple[str, list[dict]]:
    """(summary, history): the summary of the oldest part of the chat ("" when
    there is none) and the latest messages after it, oldest first, like
    load_chat_history."""

    with SessionLocal() as db:
        conversation = db.get(Conversation, conversation_id)

        if conversation is None:
            return "", []

        marker = _summary_marker(db, conversation)
        summary = (conversation.summary or "") if marker is not None else ""

        rows = (
            _after_summary(db, conversation_id, marker)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(HISTORY_MAX_MESSAGES)
            .all()
        )

    return summary, [
        {"role": row.role, "content": row.content} for row in reversed(rows)
    ]


def recent_messages(conversation_id: str, limit: int) -> list[dict]:
    """The latest remembered messages of the chat, oldest first: [{"role", "content"}]."""

    with SessionLocal() as db:
        rows = (
            _after_summary(db, conversation_id, None)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
            .all()
        )

    return [{"role": row.role, "content": row.content} for row in reversed(rows)]


def summary_state(conversation_id: str) -> dict | None:
    """What the summarizer needs: the current summary, its version, and every
    remembered message after it, oldest first. None if the chat is gone."""

    with SessionLocal() as db:
        conversation = db.get(Conversation, conversation_id)

        if conversation is None:
            return None

        marker = _summary_marker(db, conversation)
        rows = (
            _after_summary(db, conversation_id, marker)
            .order_by(Message.created_at.asc(), Message.id.asc())
            .all()
        )

        return {
            "summary": (conversation.summary or "") if marker is not None else "",
            "version": conversation.summary_version or 0,
            "messages": [
                {"id": row.id, "role": row.role, "content": row.content}
                for row in rows
            ],
        }


def save_summary(
    conversation_id: str,
    expected_version: int,
    summary: str,
    folded_ids: list[str],
) -> bool:
    """Store a new summary that covers up to the last of `folded_ids`.

    Refused (False) when the summary changed since it was read (an edit,
    forget or another summary bumped the version), or when a folded message
    was deleted or forgotten in the meantime: that text must not be saved.
    """

    if not folded_ids:
        return False

    with SessionLocal() as db:
        still_there = (
            db.query(func.count(Message.id))
            .filter(
                Message.conversation_id == conversation_id,
                Message.id.in_(folded_ids),
                _REMEMBERED,
            )
            .scalar()
        )

        if still_there != len(set(folded_ids)):
            return False

        # One conditional UPDATE: a forget or edit that commits in between
        # bumps the version, and then nothing is written
        written = (
            db.query(Conversation)
            .filter(
                Conversation.id == conversation_id,
                func.coalesce(Conversation.summary_version, 0) == expected_version,
            )
            .update(
                {
                    Conversation.summary: summary,
                    Conversation.summary_until: folded_ids[-1],
                    Conversation.summary_version: expected_version + 1,
                },
                synchronize_session=False,
            )
        )
        db.commit()

    return written == 1


# ---------- Continuing a long chat in a new one ----------

def _clear_carried(db, old: Conversation) -> None:
    """The chat that continues `old` loses its carried summary (version up, so
    a refresh started earlier cannot save). No-op when `old` was not continued."""

    if not old.continued_to:
        return

    new = db.get(Conversation, old.continued_to)

    if new is not None:
        new.carried_summary = None
        new.carried_version = (new.carried_version or 0) + 1


def _unlink_continuations(db, conversation: Conversation) -> None:
    """Before a chat is deleted: the chat continuing it keeps its messages but
    loses the summary (made from the deleted text) and the link back; the chat
    it continued can be continued again."""

    if conversation.continued_to:
        new = db.get(Conversation, conversation.continued_to)

        if new is not None:
            new.continued_from = None
            new.carried_summary = None
            new.carried_version = (new.carried_version or 0) + 1

    if conversation.continued_from:
        old = db.get(Conversation, conversation.continued_from)

        if old is not None and old.continued_to == conversation.id:
            old.continued_to = None


def existing_continuation(user_id: str, conversation_id: str) -> tuple[str, str] | None:
    """(new chat id, its title) if this chat was already continued, else None.
    Raises ConversationNotFound for a chat that is not this user's."""

    with SessionLocal() as db:
        conversation = db.get(Conversation, conversation_id)

        if conversation is None or conversation.user_id != user_id:
            raise ConversationNotFound(conversation_id)

        if not conversation.continued_to:
            return None

        new = db.get(Conversation, conversation.continued_to)

        if new is None or new.user_id != user_id:
            return None

        return new.id, new.title or ""


def continue_conversation(
    user_id: str,
    conversation_id: str,
    new_id: str,
    summary: str,
) -> tuple[str, str]:
    """Create the chat that continues `conversation_id` and return its
    (id, title). Asking again returns the same chat. The summary is made
    BEFORE this call, so no model call holds a database transaction."""

    with SessionLocal() as db:
        old = db.get(Conversation, conversation_id)

        if old is None or old.user_id != user_id:
            raise ConversationNotFound(conversation_id)

        existing = existing_continuation_in(db, old, user_id)

        if existing is not None:
            return existing

        title = unique_title(db, user_id, base_title(old.title or "")[:TITLE_CHARS])
        db.add(Conversation(
            id=new_id,
            user_id=user_id,
            title=title,
            continued_from=old.id,
            carried_summary=summary,
            carried_version=1,
            space_id=old.space_id,
        ))
        db.flush()

        # Only one caller wins: the conditional update sets the link once
        won = (
            db.query(Conversation)
            .filter(Conversation.id == old.id, Conversation.continued_to.is_(None))
            .update({Conversation.continued_to: new_id}, synchronize_session=False)
        )

        if won != 1:
            db.rollback()
            db.expire_all()
            winner = existing_continuation_in(db, db.get(Conversation, conversation_id), user_id)

            if winner is None:
                raise ConversationNotFound(conversation_id)

            return winner

        db.commit()

    return new_id, title


def existing_continuation_in(db, old: Conversation, user_id: str) -> tuple[str, str] | None:
    if not old.continued_to:
        return None

    new = db.get(Conversation, old.continued_to)

    if new is None or new.user_id != user_id:
        return None

    return new.id, new.title or ""


def continuation_links(user_id: str, conversation_id: str) -> tuple[str, str]:
    """(continued_from, continued_to) of one of the user's chats, "" for none."""

    with SessionLocal() as db:
        conversation = db.get(Conversation, conversation_id)

        if conversation is None or conversation.user_id != user_id:
            return "", ""

        return conversation.continued_from or "", conversation.continued_to or ""


def carried_state(conversation_id: str) -> dict | None:
    """What a refresh of the carried summary needs, for the chat that was
    continued: the new chat's id, its version and the old chat's remembered
    messages. None if the chat was not continued or is gone."""

    with SessionLocal() as db:
        old = db.get(Conversation, conversation_id)

        if old is None or not old.continued_to:
            return None

        new = db.get(Conversation, old.continued_to)

        if new is None:
            return None

        return {
            "new_id": new.id,
            "has_summary": bool(new.carried_summary),
            "version": new.carried_version or 0,
        }


def save_carried(new_id: str, expected_version: int, summary: str) -> bool:
    """Store a refreshed carried summary. Refused (False) when anything
    changed since the version was read."""

    with SessionLocal() as db:
        written = (
            db.query(Conversation)
            .filter(
                Conversation.id == new_id,
                func.coalesce(Conversation.carried_version, 0) == expected_version,
            )
            .update(
                {
                    Conversation.carried_summary: summary,
                    Conversation.carried_version: expected_version + 1,
                },
                synchronize_session=False,
            )
        )
        db.commit()

    return written == 1


def load_carried_summary(conversation_id: str) -> str:
    """The summary this chat carries from the chat it continues ("" if none)."""

    with SessionLocal() as db:
        conversation = db.get(Conversation, conversation_id)

        if conversation is None:
            return ""

        return conversation.carried_summary or ""
