from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, Date, Index, Integer, String
from sqlalchemy.orm import deferred

from common.crypto import EncryptedText
from common.database import UTCDateTime
from database import Base


class Space(Base):
    """A name the user groups things under (see space_repo.py). The name is encrypted."""

    __tablename__ = "spaces"

    id = Column(String, primary_key=True)
    user_id = Column(String, nullable=False, index=True)
    name = Column(EncryptedText, nullable=False)
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))


class JournalEntry(Base):
    """An entry the user wrote in their journal (see journal_repo.py)."""

    __tablename__ = "journal_entries"

    id = Column(String, primary_key=True)  # chosen by the browser (a UUID)
    user_id = Column(String, nullable=False)
    entry_date = Column(Date, nullable=False)  # a calendar day, never shifted
    title = Column(EncryptedText, nullable=False, default="")
    content = Column(EncryptedText, nullable=False, default="")
    # Offered in a chat and approved there (empty = written on the page)
    message_id = Column(String, nullable=True, index=True)
    conversation_id = Column(String, nullable=True)
    user_edited = Column(Boolean, nullable=True, default=False)
    # How the user felt (1 to 5) and their own labels: encrypted, like the text
    mood = Column(EncryptedText, nullable=True)
    tags = Column(EncryptedText, nullable=True)  # a JSON list
    # For topic search (journal_search). Large, so read only when asked for
    vector = deferred(Column(EncryptedText, nullable=True))
    space_id = Column(String, nullable=True, index=True)  # the user's space; NULL = no space
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (Index("ix_journal_user_date", "user_id", "entry_date"),)


class TrackerList(Base):
    """A named list of the user's records (see tracker_lists.py): "Groceries"
    (kind spending) or "Workouts" (kind workout). The name is encrypted."""

    __tablename__ = "tracker_lists"

    id = Column(String, primary_key=True)
    user_id = Column(String, nullable=False, index=True)
    name = Column(EncryptedText, nullable=False)
    kind = Column(String, nullable=False)  # "spending" or "workout"
    is_default = Column(Boolean, nullable=False, default=False)
    checklist = Column(Boolean, nullable=True)  # a spending list whose items are ticked off as bought
    budget = Column(EncryptedText, nullable=True)  # a decimal number as text; NULL = no budget
    budget_unit = Column(EncryptedText, nullable=True)  # "Rs"; NULL or "" = counts every record
    space_id = Column(String, nullable=True, index=True)  # the user's space; NULL = no space
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))


class UnitRate(Base):
    """How the user's units relate: 1 unit_a = per unit_b (see tracker_rates.py).
    Units are stored in lower case. All three values are encrypted."""

    __tablename__ = "unit_rates"

    id = Column(String, primary_key=True)
    user_id = Column(String, nullable=False, index=True)
    unit_a = Column(EncryptedText, nullable=False)
    unit_b = Column(EncryptedText, nullable=False)
    per = Column(EncryptedText, nullable=False)  # a decimal number as text
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))


class TrackerRecord(Base):
    """One number the user logged: an amount, a unit, a category and a day
    (see tracker_repo.py). Amount, unit, category and note are encrypted, so
    totals are added up in code after reading the user's own rows."""

    __tablename__ = "tracker_records"

    id = Column(String, primary_key=True)  # chosen by the browser, or worked out from a chat message
    user_id = Column(String, nullable=False)
    entry_date = Column(Date, nullable=False)  # a calendar day, never shifted
    amount = Column(EncryptedText, nullable=False)  # a decimal number as text
    unit = Column(EncryptedText, nullable=False, default="")
    category = Column(EncryptedText, nullable=False)
    note = Column(EncryptedText, nullable=True)
    list_id = Column(String, nullable=True, index=True)  # the user's list (tracker_lists); NULL = the default list
    done = Column(Boolean, nullable=True)  # a checklist item that has been ticked off
    detail = Column(EncryptedText, nullable=True)  # workout details as JSON: sets, reps, weight, minutes
    # Where it was approved in a chat (empty = written on the Tracker page)
    message_id = Column(String, nullable=True, index=True)
    conversation_id = Column(String, nullable=True)
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (Index("ix_tracker_user_date", "user_id", "entry_date"),)


class Reminder(Base):
    """Something the user wants to be told at a time (see reminder_repo.py). The text is encrypted; the times are
    not, because the database has to find what is due."""

    __tablename__ = "reminders"

    id = Column(String, primary_key=True)  # chosen by the browser, or worked out from a chat message
    user_id = Column(String, nullable=False, index=True)
    text = Column(EncryptedText, nullable=False)
    start_on = Column(Date, nullable=False)  # a calendar day in the zone below
    at_time = Column(String, nullable=False)  # "HH:MM" there
    zone = Column(String, nullable=False)  # "Asia/Kathmandu"
    repeat = Column(String, nullable=False)  # none | daily | weekly | monthly
    email = Column(Boolean, nullable=False, default=False)
    next_at = Column(UTCDateTime, nullable=True, index=True)  # NULL = it is over
    due_at = Column(UTCDateTime, nullable=True)  # when it went off last
    late = Column(Boolean, nullable=False, default=False)
    seen = Column(Boolean, nullable=False, default=True)  # False = in the bell
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))


class Recurring(Base):
    """A rule that adds a record to a spending list on its days (see recurring_repo.py). Amount, unit and category
    are encrypted like a record's; the days are not, because the database has to find what is due."""

    __tablename__ = "recurring"

    id = Column(String, primary_key=True)  # chosen by the browser
    user_id = Column(String, nullable=False, index=True)
    list_id = Column(String, nullable=False, index=True)
    amount = Column(EncryptedText, nullable=False)  # a decimal number as text
    unit = Column(EncryptedText, nullable=False, default="")
    category = Column(EncryptedText, nullable=False)
    repeat = Column(String, nullable=False)  # daily | weekly | monthly
    start_on = Column(Date, nullable=False)
    end_on = Column(Date, nullable=True)  # the last day it may add; NULL = until it is stopped
    zone = Column(String, nullable=False)  # where its days begin
    paused = Column(Boolean, nullable=False, default=False)
    stopped = Column(String, nullable=True)  # why it paused itself
    last_on = Column(Date, nullable=True)  # the last day it added
    next_on = Column(Date, nullable=True)  # NULL = it is over
    next_at = Column(UTCDateTime, nullable=True, index=True)  # when that day begins
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))


class StudyCard(Base):
    """A question the user can review, made from one passage of one of their documents (see study_repo.py).

    The passage is a copy of the chunk the question came from, so the source can be shown after the
    document is gone from the search index; it is deleted with the document. A card that did not come
    from a document (written by the user, or kept from a web or AI answer) has document_id "own" and
    an empty passage. Question, answer, topic, passage and the document's name are encrypted. The
    schedule fields are plain numbers and days.
    """

    __tablename__ = "study_cards"

    id = Column(String, primary_key=True)  # uuid5 of user, document, chunk and question: saving twice adds nothing
    user_id = Column(String, nullable=False, index=True)
    document_id = Column(String, nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False)
    page = Column(Integer, nullable=True)
    source_name = Column(EncryptedText, nullable=False)
    passage = Column(EncryptedText, nullable=False)
    question = Column(EncryptedText, nullable=False)
    answer = Column(EncryptedText, nullable=False)  # Markdown
    topic = Column(EncryptedText, nullable=True)
    origin = Column(String, nullable=True)  # notes | own | web | ai; empty (an older card) means notes
    due_on = Column(Date, nullable=False)  # a calendar day, never shifted
    interval_days = Column(Integer, nullable=False, default=0)
    ease = Column(Integer, nullable=False, default=250)
    reps = Column(Integer, nullable=False, default=0)
    lapses = Column(Integer, nullable=False, default=0)
    last_reviewed = Column(Date, nullable=True)
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (Index("ix_study_user_due", "user_id", "due_on"),)


class StudyRating(Base):
    """A thumb up or down for a flashcard or an answer, with a reason from a fixed list (see study_feedback.py).
    Holds no text, so there is nothing to encrypt."""

    __tablename__ = "study_ratings"

    id = Column(String, primary_key=True)  # uuid5 of user, kind and item: rating twice changes the first rating
    user_id = Column(String, nullable=False)
    kind = Column(String, nullable=False)  # card | answer
    rating = Column(String, nullable=False)  # up | down
    reason = Column(String, nullable=True)
    rated_at = Column(UTCDateTime, nullable=False)

    __table_args__ = (Index("ix_study_ratings_newest", "user_id", "kind", "rated_at"),)
