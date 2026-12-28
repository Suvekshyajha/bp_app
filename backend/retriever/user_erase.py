"""Everything the chat service holds about one user, removed for good: the account is being deleted.

Search points go first, so a failure in between leaves the rows and the whole call can be repeated. Safe to run
twice. Journal, trackers and cards are in the records service, documents in the ingestion service: the
orchestrator asks each of them itself.
"""

from sqlalchemy import column, delete, inspect, or_, select, table

import doc_summary
import graph_store
import journal_search
import qdrant_store
import study_gen
import study_guide
import temporary_chat
from database import SessionLocal
from models import Conversation, Fact, FactProposal, FactSource, GraphThread, Message
from turn import online


# The records service has these now. Its import copied them and left the old ones in this database, where no model
# names them any more
MOVED_TABLES = ("journal_entries", "tracker_records", "tracker_lists", "unit_rates")


def erase_stored(user_id: str) -> None:
    qdrant_store.delete_user_points(user_id)

    chats = select(Conversation.id).where(Conversation.user_id == user_id)
    facts = select(Fact.id).where(Fact.user_id == user_id)
    paused = select(FactProposal.thread_id).where(FactProposal.user_id == user_id)

    threads = graph_store.threads_of(user_id)

    with SessionLocal() as db:
        old = [name for name in MOVED_TABLES if name in inspect(db.connection()).get_table_names()]

        # Children before what they belong to
        for statement in (
            delete(GraphThread).where(or_(GraphThread.thread_id.in_(paused), GraphThread.thread_id.in_(threads))),
            delete(FactProposal).where(FactProposal.user_id == user_id),
            delete(FactSource).where(or_(FactSource.fact_id.in_(facts), FactSource.conversation_id.in_(chats))),
            delete(Fact).where(Fact.user_id == user_id),
            delete(Message).where(Message.conversation_id.in_(chats)),
            delete(Conversation).where(Conversation.user_id == user_id),
            *(delete(table(name, column("user_id"))).where(column("user_id") == user_id) for name in old),
        ):
            db.execute(statement, execution_options={"synchronize_session": False})

        db.commit()


def forget_kept(user_id: str) -> None:
    """What is kept in memory. Call it on the event loop: it cancels summaries that are being made."""

    for module in (doc_summary, study_gen, study_guide, temporary_chat):
        module.forget(user_id)

    journal_search.clear_caches()  # searched words are kept there without a user; it fills again by itself
    online._used.pop(user_id, None)
