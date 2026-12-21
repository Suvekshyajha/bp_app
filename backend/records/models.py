from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, Date, Index, String
from sqlalchemy.orm import deferred

from common.crypto import EncryptedText
from common.database import UTCDateTime
from database import Base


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
