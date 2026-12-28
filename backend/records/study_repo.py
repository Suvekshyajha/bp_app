"""Study cards: saving, finding what is due, reviewing, deleting.

Every query filters by user_id, so another user's card is never found or changed. A card's id is made
from the user, the document, the chunk and the question (and the answer, for a card that is not from a
document), so saving the same card twice adds nothing.
The number of cards per user is capped. Nothing here logs a question, an answer or a passage.
"""

import uuid
from datetime import date

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

import study_schedule
import validation
from database import SessionLocal
from models import StudyCard

MAX_CARDS_PER_USER = 2000
MAX_QUESTION_CHARS = 300
MAX_ANSWER_CHARS = 1500
MAX_TOPIC_CHARS = 80
MAX_PASSAGE_CHARS = 3000
MAX_NAME_CHARS = 200
KNOWN_DAYS = 21  # a card that comes back after this many days or more counts as known
OWN_DOCUMENT = "own"  # the document_id of a card that did not come from a document


def card_id(user_id: str, document_id: str, chunk_index: int, question: str, answer: str) -> str:
    text = question.casefold()

    if document_id == OWN_DOCUMENT:  # the notes' answer and the AI's answer to one question are two cards
        text += "\n" + answer.casefold()

    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{user_id}:{document_id}:{chunk_index}:{text}"))


def _card(row: StudyCard) -> dict:
    return {
        "id": row.id, "document_id": row.document_id, "source_name": row.source_name,
        "chunk_index": row.chunk_index, "page": row.page, "passage": row.passage,
        "question": row.question, "answer": row.answer,
        "topic": row.topic or "", "origin": row.origin or "notes", "due_on": row.due_on,
        "interval_days": row.interval_days, "ease": row.ease, "reps": row.reps, "lapses": row.lapses,
        "last_reviewed": row.last_reviewed,
    }


def _mine(db, user_id: str):
    return db.query(StudyCard).filter(StudyCard.user_id == user_id)


def _checked(user_id: str, document_id: str, source_name: str, given: dict) -> dict | None:
    """One card as it will be saved, or None when it is not valid."""

    question = validation.study_text(given.get("question", ""), MAX_QUESTION_CHARS)
    answer = validation.study_text(given.get("answer", ""), MAX_ANSWER_CHARS)
    passage = validation.study_text(given.get("passage", ""), MAX_PASSAGE_CHARS)
    origin = validation.study_origin(given.get("origin", ""))
    chunk = given.get("chunk_index")

    # Only a card made from the notes must show the text it came from
    if origin is None or not (question and answer and (passage or origin != "notes")) or not isinstance(chunk, int) or chunk < 0:
        return None

    page = given.get("page")

    return {
        "id": card_id(user_id, document_id, chunk, question, answer), "chunk_index": chunk,
        "page": page if isinstance(page, int) and page >= 1 else None,
        "question": question, "answer": answer, "passage": passage or "",
        "topic": validation.study_text(given.get("topic", ""), MAX_TOPIC_CHARS) or "", "origin": origin,
    }


def save_cards(user_id: str, document_id: str, source_name: str, cards: list[dict], today: date) -> tuple[int, int]:
    """(saved, skipped). A card that is not valid, is already saved, or does not fit under the cap is
    skipped; the rest are saved. Never raises for a bad card."""

    if not validation.identifier(document_id):
        return 0, len(cards)

    name = validation.study_text(source_name, MAX_NAME_CHARS) or "document"
    prepared, seen = [], set()

    for given in cards:
        checked = _checked(user_id, document_id, name, given)

        if checked is not None and checked["id"] not in seen:
            seen.add(checked["id"])
            prepared.append(checked)

    saved = 0

    with SessionLocal() as db:
        existing = {
            row[0] for row in db.query(StudyCard.id).filter(
                StudyCard.user_id == user_id, StudyCard.id.in_([item["id"] for item in prepared]),
            )
        } if prepared else set()
        room = MAX_CARDS_PER_USER - _mine(db, user_id).count()
        start = study_schedule.first_state(today)

        for item in prepared:
            if item["id"] in existing or saved >= room:
                continue

            db.add(StudyCard(
                user_id=user_id, document_id=document_id, source_name=name,
                due_on=start["due_on"], interval_days=start["interval_days"], ease=start["ease"],
                reps=start["reps"], lapses=start["lapses"], **item,
            ))
            saved += 1

        try:
            db.commit()
        except IntegrityError:  # the same card saved at the same moment: whatever is there stays
            db.rollback()
            saved = 0

    return saved, len(cards) - saved


def _topic_key(topic: str | None) -> str:
    """"Cell biology" and "cell  Biology" are one topic."""

    return " ".join((topic or "").split()).casefold()


def due(user_id: str, today: date, limit: int, topic: str | None = None) -> list[dict]:
    """Cards due on or before `today`, the longest overdue first; with a `topic` only its cards ("" = those
    without one). A topic is encrypted, so it is compared here and not in SQL."""

    with SessionLocal() as db:
        found = _mine(db, user_id).filter(StudyCard.due_on <= today).order_by(StudyCard.due_on, StudyCard.id)

        if topic is None:
            return [_card(row) for row in found.limit(max(limit, 0))]

        wanted = _topic_key(topic)
        ids = [card for card, name in found.with_entities(StudyCard.id, StudyCard.topic) if _topic_key(name) == wanted]
        rows = found.filter(StudyCard.id.in_(ids[:max(limit, 0)]))

        return [_card(row) for row in rows]


def topics(user_id: str, today: date) -> list[dict]:
    """How far the user is with each topic. The weakest first: the most forgotten for its size, then the one with
    the smallest part known."""

    found: dict[str, dict] = {}

    with SessionLocal() as db:
        rows = _mine(db, user_id).order_by(StudyCard.created_at, StudyCard.id).with_entities(
            StudyCard.topic, StudyCard.due_on, StudyCard.interval_days, StudyCard.lapses,
        )

        for topic, due_on, interval, lapses in rows:
            name = " ".join((topic or "").split())
            entry = found.setdefault(_topic_key(topic), {"topic": name, "cards": 0, "due": 0, "known": 0, "lapses": 0})
            entry["cards"] += 1
            entry["due"] += due_on <= today
            entry["known"] += interval >= KNOWN_DAYS
            entry["lapses"] += lapses

    return sorted(found.values(), key=lambda one: (-one["lapses"] / one["cards"], one["known"] / one["cards"], one["topic"].casefold()))


def counts(user_id: str, today: date) -> dict:
    with SessionLocal() as db:
        def count(*conditions) -> int:
            return db.query(func.count(StudyCard.id)).filter(StudyCard.user_id == user_id, *conditions).scalar() or 0

        return {
            "total": count(),
            "due": count(StudyCard.due_on <= today),
            "new": count(StudyCard.reps == 0, StudyCard.last_reviewed.is_(None)),
            "reviewed_today": count(StudyCard.last_reviewed == today),
        }


def review(user_id: str, card_id_: str, grade: str, today: date) -> dict | None:
    """Move one of the user's cards by the schedule. None when it is not theirs."""

    with SessionLocal() as db:
        row = _mine(db, user_id).filter(StudyCard.id == card_id_).first()

        if row is None:
            return None

        after = study_schedule.next_state(
            {"due_on": row.due_on, "interval_days": row.interval_days, "ease": row.ease,
             "reps": row.reps, "lapses": row.lapses},
            grade, today,
        )
        row.due_on, row.interval_days, row.ease = after["due_on"], after["interval_days"], after["ease"]
        row.reps, row.lapses, row.last_reviewed = after["reps"], after["lapses"], today
        db.commit()

        return _card(row)


def for_document(user_id: str, document_id: str, limit: int) -> list[dict]:
    with SessionLocal() as db:
        rows = (
            _mine(db, user_id).filter(StudyCard.document_id == document_id)
            .order_by(StudyCard.chunk_index, StudyCard.id).limit(max(limit, 0)).all()
        )

        return [_card(row) for row in rows]


def all_cards(user_id: str, limit: int) -> list[dict]:
    """The user's cards from everywhere, newest first."""

    with SessionLocal() as db:
        rows = _mine(db, user_id).order_by(StudyCard.created_at.desc(), StudyCard.id).limit(max(limit, 0)).all()

        return [_card(row) for row in rows]


def update_card(user_id: str, card_id_: str, question: str, answer: str, topic: str) -> dict | None:
    """Change the texts of one of the user's cards; its id and schedule stay. None when it is not theirs.
    The texts are already checked by the caller."""

    with SessionLocal() as db:
        row = _mine(db, user_id).filter(StudyCard.id == card_id_).first()

        if row is None:
            return None

        row.question, row.answer, row.topic = question, answer, topic
        db.commit()

        return _card(row)


def delete_card(user_id: str, card_id_: str) -> bool:
    with SessionLocal() as db:
        removed = _mine(db, user_id).filter(StudyCard.id == card_id_).delete(synchronize_session=False)
        db.commit()

        return removed > 0


def delete_for_document(user_id: str, document_id: str) -> int:
    with SessionLocal() as db:
        removed = _mine(db, user_id).filter(StudyCard.document_id == document_id).delete(synchronize_session=False)
        db.commit()

        return removed
