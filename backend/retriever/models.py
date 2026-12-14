from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import deferred, relationship

from common.database import UTCDateTime
from crypto import EncryptedText
from database import Base


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(String, primary_key=True, index=True)

    # No ForeignKey: users live in the orchestrator's database, and a foreign
    # key cannot point into another SQLite file. The orchestrator has already
    # checked who the user is before it calls this service.
    user_id = Column(String, nullable=False)

    # Encrypted at rest (see crypto.py)
    title = Column(EncryptedText, nullable=True)

    # Rolling summary of the oldest part of the chat (see summary.py).
    # Encrypted: it is made from message text. `summary_until` is the id of
    # the last message it covers; only messages after it are sent as history.
    # `summary_version` goes up on every write or reset, so a background
    # summary that was started before an edit or a forget cannot be saved.
    summary = Column(EncryptedText, nullable=True)
    summary_until = Column(String, nullable=True)
    summary_version = Column(Integer, nullable=True)

    # A chat continued in a new one (see repository.continue_conversation).
    # `carried_summary` is the new chat's memory of the old one, encrypted: it
    # is made from message text. It is separate from `summary`, whose
    # `summary_until` points at a message of the same chat. `carried_version`
    # guards a background refresh the same way `summary_version` does.
    continued_from = Column(String, nullable=True)
    continued_to = Column(String, nullable=True)
    carried_summary = Column(EncryptedText, nullable=True)
    carried_version = Column(Integer, nullable=True)
    created_at = Column(
        UTCDateTime,
        default=lambda: datetime.now(timezone.utc),
    )

    messages = relationship(
        "Message",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Message.created_at",
    )

    __table_args__ = (
        # Lists a user's chats
        Index("ix_conversations_user", "user_id"),
    )


class Message(Base):
    __tablename__ = "messages"

    id = Column(String, primary_key=True, index=True)
    conversation_id = Column(
        String,
        ForeignKey("conversations.id"),
        nullable=False,
    )
    role = Column(String, nullable=False)

    # Encrypted at rest (see crypto.py)
    content = Column(EncryptedText, nullable=False)

    # Assistant messages only: the "related past messages" the answer was
    # written with, as JSON text, encrypted like the content (it contains
    # message text). NULL for user messages and for older answers.
    context = Column(EncryptedText, nullable=True)

    # True = the user asked the assistant to forget it. Still shown in the
    # chat, but never used as history, memory or a source. NULL = remembered.
    forgotten = Column(Boolean, nullable=True)

    # User messages only: the documents attached to the question, as JSON
    # [{"document_id", "filename"}], encrypted (file names are user text).
    # NULL = no documents.
    attachments = Column(EncryptedText, nullable=True)

    # Assistant messages only: the budget cards shown with the answer, as they
    # were then, as JSON (see tracker_budget.snapshot), encrypted (list names,
    # items and amounts are user text). NULL = none.
    cards = Column(EncryptedText, nullable=True)
    created_at = Column(
        UTCDateTime,
        default=lambda: datetime.now(timezone.utc),
    )

    conversation = relationship("Conversation", back_populates="messages")

    __table_args__ = (
        # Lets a page of one chat's messages be read straight from the index
        Index(
            "ix_messages_conversation_created",
            "conversation_id",
            "created_at",
            "id",
        ),
    )


class Fact(Base):
    """A short, durable statement about the user ("prefers Python"),
    distilled from their messages (see facts.py) or written by the user."""

    __tablename__ = "facts"

    id = Column(String, primary_key=True)
    user_id = Column(String, nullable=False)

    # Encrypted at rest: it is made from message text
    content = Column(EncryptedText, nullable=False)

    # True = written or edited by the user. Such a fact belongs to the user:
    # forgetting or deleting its source messages does not remove it.
    user_edited = Column(Boolean, nullable=False, default=False)
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))

    sources = relationship(
        "FactSource", back_populates="fact", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_facts_user", "user_id"),)


class FactSource(Base):
    """A message a fact was taken from. A fact the user has not edited lives
    only as long as at least one of its source messages is remembered."""

    __tablename__ = "fact_sources"

    id = Column(Integer, primary_key=True, autoincrement=True)
    fact_id = Column(String, ForeignKey("facts.id"), nullable=False)
    message_id = Column(String, nullable=False)
    conversation_id = Column(String, nullable=False)

    fact = relationship("Fact", back_populates="sources")

    __table_args__ = (
        UniqueConstraint("fact_id", "message_id", name="uq_fact_source"),
        Index("ix_fact_sources_message", "message_id"),
    )


class FactProposal(Base):
    """Facts proposed from one question, waiting for the user's approval.

    The turn's graph is paused (LangGraph interrupt) at approve_facts; its
    saved state is in GraphThread under the same thread_id. Deleted when the
    user decides, or when the question is deleted or forgotten.
    """

    __tablename__ = "fact_proposals"

    thread_id = Column(String, primary_key=True)
    user_id = Column(String, nullable=False)
    conversation_id = Column(String, nullable=False)
    message_id = Column(String, nullable=False)  # the user's question

    # [{"index", "op", "text", "previous"}] as JSON, encrypted (user text)
    items = Column(EncryptedText, nullable=False)
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        Index("ix_fact_proposals_user", "user_id"),
        Index("ix_fact_proposals_message", "message_id"),
    )


class GraphThread(Base):
    """The saved state of a paused graph run (see graph_store.py), encrypted.
    Only paused runs are kept; a finished run's thread is deleted."""

    __tablename__ = "graph_threads"

    thread_id = Column(String, primary_key=True)
    data = Column(EncryptedText, nullable=False)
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
