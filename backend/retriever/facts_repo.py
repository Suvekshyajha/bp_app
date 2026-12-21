"""Everything that reads or writes the facts tables (see models.Fact).

Synchronous, one short session per call; callers in the event loop use
asyncio.to_thread. Every query filters by user_id.

Provenance rule: a fact the user has not edited lives only while at least
one of its source messages exists and is remembered. drop_sources() applies
it and is called from the same transaction that deletes or forgets messages.
SQL is the source of truth: a Qdrant point whose fact row is gone is ignored.
"""

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, or_

import journal_repo
from database import SessionLocal
from models import Fact, FactProposal, FactSource, GraphThread, Message


# Most facts one user can have; extraction stops adding beyond it
MAX_FACTS_PER_USER = 200
MAX_FACT_CHARS = 300

_REMEMBERED = or_(Message.forgotten.is_(None), Message.forgotten.is_(False))


class FactNotFound(Exception):
    pass


class TooManyFacts(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _item(fact: Fact) -> dict:
    sources = sorted(fact.sources, key=lambda source: source.id)
    first = sources[0] if sources else None

    return {
        "id": fact.id,
        "content": fact.content,
        "user_edited": bool(fact.user_edited),
        "created_at": fact.created_at,
        "updated_at": fact.updated_at,
        "conversation_id": first.conversation_id if first else "",
        "message_id": first.message_id if first else "",
    }


def count_facts(user_id: str) -> int:
    with SessionLocal() as db:
        return db.query(func.count(Fact.id)).filter(Fact.user_id == user_id).scalar()


def list_facts(user_id: str) -> list[dict]:
    """All of the user's facts, newest change first."""

    with SessionLocal() as db:
        rows = (
            db.query(Fact)
            .filter(Fact.user_id == user_id)
            .order_by(Fact.updated_at.desc(), Fact.id)
            .limit(MAX_FACTS_PER_USER)
            .all()
        )
        return [_item(row) for row in rows]


def facts_by_ids(user_id: str, fact_ids: list[str]) -> list[dict]:
    """These facts of this user, in the order of `fact_ids` (unknown ids and
    other users' facts are left out)."""

    if not fact_ids:
        return []

    with SessionLocal() as db:
        rows = (
            db.query(Fact)
            .filter(Fact.user_id == user_id, Fact.id.in_(fact_ids))
            .all()
        )
        found = {row.id: _item(row) for row in rows}

    return [found[fact_id] for fact_id in fact_ids if fact_id in found]


def _clean_text(text: str) -> str:
    text = " ".join((text or "").split())

    if not text:
        raise ValueError("A fact cannot be empty")

    return text[:MAX_FACT_CHARS]


def create_fact(user_id: str, text: str) -> dict:
    """A fact written by the user (no source message)."""

    with SessionLocal() as db:
        if db.query(func.count(Fact.id)).filter(Fact.user_id == user_id).scalar() >= MAX_FACTS_PER_USER:
            raise TooManyFacts()

        fact = Fact(
            id=str(uuid.uuid4()),
            user_id=user_id,
            content=_clean_text(text),
            user_edited=True,
            created_at=_now(),
            updated_at=_now(),
        )
        db.add(fact)
        db.commit()
        db.refresh(fact)
        return _item(fact)


def edit_fact(user_id: str, fact_id: str, text: str) -> dict:
    """The user changed a fact: it becomes theirs (see the provenance rule)."""

    with SessionLocal() as db:
        fact = db.query(Fact).filter(Fact.user_id == user_id, Fact.id == fact_id).first()

        if fact is None:
            raise FactNotFound(fact_id)

        fact.content = _clean_text(text)
        fact.user_edited = True
        fact.updated_at = _now()
        db.commit()
        db.refresh(fact)
        return _item(fact)


def delete_facts(user_id: str, fact_ids: list[str] | None) -> list[str]:
    """Delete these facts of the user (None = all of them). Returns the ids."""

    with SessionLocal() as db:
        query = db.query(Fact).filter(Fact.user_id == user_id)

        if fact_ids is not None:
            query = query.filter(Fact.id.in_(fact_ids))

        rows = query.all()
        ids = [row.id for row in rows]

        for row in rows:
            db.delete(row)  # cascades to its sources

        db.commit()

    return ids


def fact_ids_of_user(user_id: str, fact_ids: list[str] | None) -> list[str]:
    with SessionLocal() as db:
        query = db.query(Fact.id).filter(Fact.user_id == user_id)

        if fact_ids is not None:
            query = query.filter(Fact.id.in_(fact_ids))

        return [row.id for row in query.all()]


# ---------- Provenance ----------

def _orphans(db, message_ids: list[str]) -> list[str]:
    """Facts (not user-edited) that have sources among `message_ids` and no
    remembered source outside them."""

    touched = {
        row.fact_id
        for row in db.query(FactSource.fact_id)
        .filter(FactSource.message_id.in_(message_ids))
        .all()
    }

    if not touched:
        return []

    keep = {
        row.fact_id
        for row in db.query(FactSource.fact_id)
        .join(Message, Message.id == FactSource.message_id)
        .filter(
            FactSource.fact_id.in_(touched),
            ~FactSource.message_id.in_(message_ids),
            _REMEMBERED,
        )
        .all()
    }

    edited = {
        row.id
        for row in db.query(Fact.id)
        .filter(Fact.id.in_(touched), Fact.user_edited.is_(True))
        .all()
    }

    return sorted(touched - keep - edited)


def orphaned_by(message_ids: list[str]) -> list[str]:
    """The facts that drop_sources(message_ids) would delete. Read first, so
    their search points can be removed before the SQL rows."""

    if not message_ids:
        return []

    with SessionLocal() as db:
        return _orphans(db, list(message_ids))


def drop_sources(db, message_ids: list[str]) -> list[str]:
    """In the caller's session: delete the facts left with no remembered
    source, and the source rows of these messages. Returns the deleted ids."""

    if not message_ids:
        return []

    # A question that is deleted or forgotten must not be turned into facts
    # later: its waiting proposal and paused graph go too
    _drop_proposals(db, list(message_ids))

    # Journal entries approved from these messages go the same way, but they
    # live in the records service: the callers drop them there first
    # (journal_repo.drop_for_messages), before this transaction

    orphans = _orphans(db, list(message_ids))

    for fact in db.query(Fact).filter(Fact.id.in_(orphans)).all():
        db.delete(fact)

    db.query(FactSource).filter(FactSource.message_id.in_(message_ids)).delete(
        synchronize_session=False
    )

    return orphans


# ---------- Extraction results ----------

def apply_changes(
    user_id: str,
    conversation_id: str,
    message_id: str,
    changes: list[dict],
) -> tuple[list[dict], list[str]]:
    """Apply what the extractor decided, in one transaction.

    `changes` items:
      {"op": "add", "text"}              a new fact
      {"op": "update", "id", "text"}     same fact, better wording
      {"op": "replace", "id", "text"}    the old fact is no longer true
      {"op": "confirm", "id"}            said again: only a new source

    Each one gets `message_id` as a source. Nothing is written if that message
    is gone or forgotten (forgotten text must not become a fact). Returns
    (the new or changed facts, with their "op"; the ids of deleted facts).
    """

    if not changes:
        return [], []

    with SessionLocal() as db:
        source = (
            db.query(Message.id)
            .filter(
                Message.id == message_id,
                Message.conversation_id == conversation_id,
                _REMEMBERED,
            )
            .first()
        )

        if source is None:
            return [], []

        count = db.query(func.count(Fact.id)).filter(Fact.user_id == user_id).scalar()
        changed: list[tuple[str, Fact]] = []
        removed: list[str] = []

        def own(fact_id):
            return (
                db.query(Fact)
                .filter(Fact.user_id == user_id, Fact.id == fact_id)
                .first()
            )

        def add_source(fact):
            if not any(s.message_id == message_id for s in fact.sources):
                fact.sources.append(
                    FactSource(message_id=message_id, conversation_id=conversation_id)
                )

        for change in changes:
            op = change.get("op")
            fact = own(change["id"]) if change.get("id") else None

            if op in ("update", "replace", "confirm") and fact is None:
                continue  # unknown id (or another user's): ignore it

            if op == "confirm":
                add_source(fact)
                continue

            if op == "update":
                fact.content = _clean_text(change["text"])
                fact.updated_at = _now()
                add_source(fact)
                changed.append(("update", fact))
                continue

            if op == "replace":
                removed.append(fact.id)
                db.delete(fact)
                count -= 1

            if op in ("add", "replace"):
                if count >= MAX_FACTS_PER_USER:
                    continue

                new = Fact(
                    id=str(uuid.uuid4()),
                    user_id=user_id,
                    content=_clean_text(change["text"]),
                    user_edited=False,
                    created_at=_now(),
                    updated_at=_now(),
                )
                db.add(new)
                add_source(new)
                count += 1
                changed.append((op, new))

        db.commit()

        return [{**_item(fact), "op": op} for op, fact in changed], removed


# ---------- Proposals waiting for the user's approval ----------

def _proposal_item(row: FactProposal) -> dict:
    return {
        "thread_id": row.thread_id,
        "conversation_id": row.conversation_id,
        "message_id": row.message_id,
        "items": json.loads(row.items),
        "created_at": row.created_at,
    }


def save_proposal(
    thread_id: str,
    user_id: str,
    conversation_id: str,
    message_id: str,
    items: list[dict],
) -> None:
    with SessionLocal() as db:
        db.merge(FactProposal(
            thread_id=thread_id,
            user_id=user_id,
            conversation_id=conversation_id,
            message_id=message_id,
            items=json.dumps(items),
            created_at=_now(),
        ))
        db.commit()


def list_proposals(user_id: str) -> list[dict]:
    """This user's waiting proposals, newest first."""

    with SessionLocal() as db:
        rows = (
            db.query(FactProposal)
            .filter(FactProposal.user_id == user_id)
            .order_by(FactProposal.created_at.desc())
            .limit(MAX_FACTS_PER_USER)
            .all()
        )
        return [_proposal_item(row) for row in rows]


def proposals_for_messages(user_id: str, message_ids: list[str]) -> dict[str, dict]:
    """{question id: proposal} for these questions of this user."""

    if not message_ids:
        return {}

    with SessionLocal() as db:
        rows = (
            db.query(FactProposal)
            .filter(FactProposal.user_id == user_id, FactProposal.message_id.in_(message_ids))
            .all()
        )
        return {row.message_id: _proposal_item(row) for row in rows}


def claim_proposal(user_id: str, thread_id: str) -> dict | None:
    """Take a waiting proposal of this user (the row is deleted), so it can
    be decided only once. None if there is none."""

    with SessionLocal() as db:
        row = (
            db.query(FactProposal)
            .filter(FactProposal.user_id == user_id, FactProposal.thread_id == thread_id)
            .first()
        )

        if row is None:
            return None

        item = _proposal_item(row)
        db.delete(row)
        db.commit()

    return item


def put_back_proposal(item: dict, user_id: str) -> None:
    """Undo claim_proposal after a failure, so the user can try again."""

    save_proposal(
        item["thread_id"], user_id, item["conversation_id"], item["message_id"], item["items"]
    )


def _drop_proposals(db, message_ids: list[str]) -> None:
    thread_ids = [
        row.thread_id
        for row in db.query(FactProposal.thread_id)
        .filter(FactProposal.message_id.in_(message_ids))
        .all()
    ]

    if not thread_ids:
        return

    db.query(FactProposal).filter(FactProposal.thread_id.in_(thread_ids)).delete(
        synchronize_session=False
    )
    db.query(GraphThread).filter(GraphThread.thread_id.in_(thread_ids)).delete(
        synchronize_session=False
    )
