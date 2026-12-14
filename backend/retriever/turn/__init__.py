"""One chat turn, from the question to the saved answer.

`run_turn` is a plain async generator with no gRPC in it: it yields what
happened (the retrieved context, each token, the final summary) and raises
if something goes wrong. main.py turns those into gRPC messages and gRPC
status codes. That keeps the turn easy to test.

Stopping: if the caller goes away (the user pressed stop, or the browser
closed) the generator is cancelled. Whatever was written so far is still
saved, because the saving runs shielded in a `finally` block.

The graph nodes live in the module for their part of the turn:

  guard     check_input, refuse          (prompt injections)
  replay    check_replay, replay         (the same question again)
  memory    cut_old, load_history        (+ indexing, memory search, forget)
  rewrite   rewrite_question
  planning  split_question, retrieve_part, merge_parts   (sub-questions, searched in parallel)
  search    plan_search, retrieve_chat, review_search, retry_search
  care      assess_care                  (care level, helplines)
  online    search_web                   (when to search the web, and the search)
  answer    emit_context, save_question, generate
  approval  propose_facts, approve_facts, save_facts
  journal   answer_journal                (questions answered from the journal)
  run       run_turn, resolve_facts      (runs the graph from turn_graph.py)
  shared    TurnState, events, errors, _logged, _writer
  jobs      background tasks, the one-turn-per-question lock

Only the public API is exported here. Tests replace a name on the module
that uses it (for example turn.answer.stream_response); this file exports
none of those names on purpose, so a patch aimed at the wrong place fails
instead of silently doing nothing.
"""

from turn.journal import summarize as summarize_journal
from turn.memory import search_memories, set_message_forgotten
from turn.replay import answer_id_for
from turn.run import resolve_facts, resolve_proposal, run_turn
from turn.shared import (
    DOC_FIELDS,
    WEB_FIELDS,
    BudgetShown,
    Context,
    DocumentNotFound,
    DocumentNotReady,
    Done,
    FactsProposed,
    MessageNotFound,
    ProposalNotFound,
    Token,
    TurnInProgress,
)

__all__ = [
    "DOC_FIELDS", "BudgetShown", "Context", "DocumentNotFound", "DocumentNotReady", "Done",
    "FactsProposed", "MessageNotFound", "ProposalNotFound", "Token",
    "TurnInProgress", "WEB_FIELDS", "answer_id_for", "resolve_facts", "resolve_proposal", "run_turn",
    "search_memories", "set_message_forgotten", "summarize_journal",
]
