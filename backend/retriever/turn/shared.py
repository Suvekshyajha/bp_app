"""What every part of a chat turn shares: the graph state, the events a
turn sends, its errors, and the node helpers _logged and _writer.

_writer is called as shared._writer() everywhere, so a test that replaces
it here replaces it for every node.
"""

import functools
import logging
import operator
import time
from dataclasses import dataclass, field
from typing import Annotated, TypedDict

logger = logging.getLogger("turn")

# What is kept (and sent to the client) for a document excerpt, next to the
# usual id / score / role / content / timestamp.
DOC_FIELDS = ("document_id", "filename", "chunk_index", "section_title", "page", "chunk_type")
# The same for a web source
WEB_FIELDS = ("filename", "section_title", "url", "source_kind", "web_query")


class DocumentNotFound(Exception):
    """A document id does not exist or belongs to someone else (the same
    answer for both, so ids cannot be probed)."""


class DocumentNotReady(Exception):
    """A document is still being processed by the ingestion worker."""


# ---------- What a turn yields ----------

@dataclass
class Context:
    results: list[dict]  # [{"id", "score", "payload": {...}}], best first


@dataclass
class Token:
    text: str


@dataclass
class Done:
    user_message_id: str
    assistant_message_id: str
    answer: str


@dataclass
class FactsProposed:
    """Sent after Done when the question suggests facts about the user. The
    turn's graph is then paused until the user decides (resolve_facts)."""

    thread_id: str
    user_message_id: str
    assistant_message_id: str
    items: list[dict] = field(default_factory=list)  # [{"index", "op", "text", "previous"}]


@dataclass
class BudgetShown:
    """Sent after Done when the reply is about a list's budget: where it stands
    now (tracker_budget.snapshot). It is also saved with the assistant message."""

    assistant_message_id: str
    card: dict


class ProposalNotFound(Exception):
    """No waiting proposal with this id for this user (or already decided)."""


class MessageNotFound(Exception):
    """There is no such question in the chat (for example it was never saved)."""


class TurnInProgress(Exception):
    """The same question is already being answered and did not finish in time."""


def _logged(name: str):
    """One log line per node: its name and how long it took.

    Never logs the question, the answer or any document text. The line is
    written in `finally`, so a failed or stopped node (the stop button) is
    logged too. The request id comes from the logging context that main.py
    sets; LangGraph runs each node in a task that copies that context.
    """

    def wrap(node):
        @functools.wraps(node)
        async def timed(state):
            started = time.monotonic()

            try:
                return await node(state)
            finally:
                logger.info(
                    "node=%s ms=%d", name, (time.monotonic() - started) * 1000
                )

        return timed

    return wrap


class TurnState(TypedDict, total=False):
    # inputs
    user_id: str
    conversation_id: str
    query: str
    user_message_id: str | None
    regenerate: bool
    document_ids: list[str]
    space_id: str  # the chat's own space: what is searched stays inside it ("" = everything of the user's)
    web_mode: str  # "" (off), "auto" or "always"
    journal_asked: dict | None  # a journal question the model recognised: from, to, topic as text
    time_zone: str  # the browser's zone name, for journal dates ("" = UTC)
    # working data
    saved: dict | None  # what repository.get_turn_state found (for the replay check)
    history: list[dict]
    summary: str  # rolling summary of the chat before `history` ("" = none)
    carried_summary: str  # summary of the chat this one continues ("" = none)
    search_query: str  # the question rephrased, used only to search
    library: list[dict]
    vectors: dict | None
    chat_results: list[dict]
    facts: list[str]  # what is known about the user, related to the question
    parts: list[dict]  # sub-questions from split_question; [] = one plain search
    part_results: Annotated[list[dict], operator.add]  # one entry per retrieve_part
    empty_parts: list[str]  # labels of the parts that found nothing (2+ parts only)
    doc_results: list[dict]
    web_results: list[dict]  # from search_web, numbered after doc_results
    results: list[dict]  # chat_results + doc_results + web_results
    search_retried: bool  # retry_search has run (it runs at most once)
    no_document_match: bool  # documents were searched twice and nothing matched
    thread_id: str  # this run's checkpointer thread (graph_store)
    fact_changes: list[dict]  # facts proposed from the question, not saved yet
    fact_decisions: list[dict]  # the user's answer to the proposal
    remembered: list[str]  # the facts saved after approval
    journaled: int  # journal entries saved after approval
    recorded: int  # number records saved after approval
    reminded: int  # reminders set after approval
    reminder_problem: str  # why one could not be, in words for the user
    recorded_lists: list[str]  # the ids of the lists those records went into
    injection_found: bool  # set by check_input
    tracker: dict | None  # what read_tracker found in the message (text only: it is saved when the graph pauses)
    care_level: str  # set by assess_care, one of CARE_LEVELS
    # outputs
    assistant_message_id: str
    answer: str


def _writer():
    """The function that sends one event to the caller of graph.astream().

    The import is inside the function so this module still loads where
    langgraph is not installed yet. Tests replace this name with a fake.
    """

    from langgraph.config import get_stream_writer

    return get_stream_writer()
