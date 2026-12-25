"""What a user thinks of their flashcards and answers: a thumb up or down and one reason from a fixed list.

There is no field for the user's own words, so a rating can carry no instruction to the model. The retriever
gets only how often each reason was given and turns that into sentences of its own. Every query filters by
user_id, so a rating changes nothing for anybody else. A rating outlives its card: a bad card is often deleted
right after it is rated, and the rating holds no text of it.
"""

import uuid
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import StudyCard, StudyRating

KINDS = ("card", "answer")
RATINGS = ("up", "down", "")
REASONS = ("wrong", "incomplete", "unclear", "off_topic", "bad_source", "too_easy", "too_hard")
RECENT = 20                     # only the newest ratings count, so a thumb up slowly undoes older complaints
MAX_RATINGS_PER_KIND = 200      # the oldest go first


def valid(kind: str, rating: str, reason: str) -> bool:
    return kind in KINDS and rating in RATINGS and (not reason or (rating == "down" and reason in REASONS))


def _mine(db, user_id: str, kind: str):
    return db.query(StudyRating).filter(StudyRating.user_id == user_id, StudyRating.kind == kind)


def rate(user_id: str, kind: str, item_id: str, rating: str, reason: str) -> bool:
    """Save, change or take back one rating. False when the card is not the user's."""

    key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{user_id}:{kind}:{item_id}"))

    with SessionLocal() as db:
        if not rating:
            _mine(db, user_id, kind).filter(StudyRating.id == key).delete(synchronize_session=False)
            db.commit()

            return True

        if kind == "card" and not db.query(StudyCard.id).filter(StudyCard.user_id == user_id, StudyCard.id == item_id).first():
            return False

        for _attempt in range(2):
            row = _mine(db, user_id, kind).filter(StudyRating.id == key).first()

            if row is None:
                row = StudyRating(id=key, user_id=user_id, kind=kind)
                db.add(row)

            row.rating, row.reason, row.rated_at = rating, reason or None, datetime.now(timezone.utc)

            try:
                db.commit()
                break
            except IntegrityError:  # the same item rated at the same moment: change that rating instead
                db.rollback()

        old = [
            found for (found,) in db.query(StudyRating.id)
            .filter(StudyRating.user_id == user_id, StudyRating.kind == kind)
            .order_by(StudyRating.rated_at.desc(), StudyRating.id).offset(MAX_RATINGS_PER_KIND)
        ]

        if old:
            _mine(db, user_id, kind).filter(StudyRating.id.in_(old)).delete(synchronize_session=False)
            db.commit()

    return True


def reasons(user_id: str, kind: str) -> list[tuple[str, int]]:
    """How often each reason was given among the newest ratings, the most frequent first."""

    with SessionLocal() as db:
        rows = _mine(db, user_id, kind).order_by(StudyRating.rated_at.desc(), StudyRating.id).limit(RECENT).all()

        return Counter(row.reason for row in rows if row.reason).most_common()
