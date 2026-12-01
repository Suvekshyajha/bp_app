"""The chat turn as a LangGraph graph.

Only the wiring lives here. The node functions are in the `turn` package, one
module per part of the turn (turn/__init__.py lists them).

turn.run imports this file inside run_turn (not at the top) and passes the
package's OWN nodes (turn.run._graph_nodes()) to get_graph(). This file never
imports `turn` at load time, so the nodes always belong to the package whose
run_turn is running (the tests load their own copy of `turn` with fakes, and
that copy must use its own nodes; `sys.modules["turn"]` can point somewhere
else by then).

    START -> check_input --refuse--> refuse -> END
                  |continue
                  v
             check_replay --replay--> replay -> END
                  |fresh
                  v
    cut_old -> load_history -> rewrite_question -> plan_search
                                                        |
                                    +-------------------+-------------------+
                                    v                   v                   v
                              retrieve_chat       retrieve_docs        assess_care
                                    +-------------------+-------------------+
                                                        v
                                  review_search --no excerpt--> retry_search
                                                        |                |
                                                        v                v
                              emit_context -> save_question -> generate
                                                                    |
                                                              propose_facts --none--> END
                                                                    |some
                                                              approve_facts (pauses)
                                                                    |
                                                               save_facts -> END

approve_facts pauses the graph (LangGraph interrupt) until the user approves
the proposed facts; resolve_facts resumes it. The checkpointer that keeps a
paused run is graph_store.saver.

The two searches and assess_care run at the same time (they write different
state keys, so no reducer is needed) and emit_context waits for all three.
"""

from langgraph.graph import END, START, StateGraph

# The "fresh" path, in order. The steps in PARALLEL run at the same time.
BEFORE_SEARCH = ["cut_old", "load_history", "rewrite_question", "plan_search"]
PARALLEL = ["retrieve_chat", "retrieve_docs", "assess_care"]
AFTER_SEARCH = ["emit_context", "save_question", "generate"]
JOIN = "review_search"  # waits for the parallel steps, then may retry once


def _default_nodes():
    """The nodes of the `turn` package on the import path. Imported here, not
    at the top: the package imports this file."""

    from turn.run import _graph_nodes

    return _graph_nodes()


def build(turn=None):
    """Build and compile the graph. Its checkpointer (graph_store.saver) only
    keeps runs paused for fact approval; everything else is saved in SQLite
    and Qdrant.

    `turn` is anything that has the node functions, `TurnState` and the
    route_after_* functions as attributes (default: turn.run._graph_nodes()
    of the `turn` package on the import path)."""

    if turn is None:
        turn = _default_nodes()

    g = StateGraph(turn.TurnState)

    g.add_node("check_input", turn.node_check_input)
    g.add_node("refuse", turn.node_refuse)
    g.add_node("check_replay", turn.node_check_replay)
    g.add_node("replay", turn.node_replay)
    g.add_node("cut_old", turn.node_cut_old)
    g.add_node("load_history", turn.node_load_history)
    g.add_node("rewrite_question", turn.node_rewrite_question)
    g.add_node("plan_search", turn.node_plan_search)
    g.add_node("retrieve_chat", turn.node_retrieve_chat)
    g.add_node("retrieve_docs", turn.node_retrieve_docs)
    g.add_node("assess_care", turn.node_assess_care)
    g.add_node("review_search", turn.node_review_search)
    g.add_node("retry_search", turn.node_retry_search)
    g.add_node("emit_context", turn.node_emit_context)
    g.add_node("save_question", turn.node_save_question)
    g.add_node("generate", turn.node_generate)
    g.add_node("propose_facts", turn.node_propose_facts)
    g.add_node("approve_facts", turn.node_approve_facts)
    g.add_node("save_facts", turn.node_save_facts)

    g.add_edge(START, "check_input")
    g.add_conditional_edges(
        "check_input",
        turn.route_after_input,
        {"refuse": "refuse", "continue": "check_replay"},
    )
    g.add_edge("refuse", END)

    g.add_conditional_edges(
        "check_replay",
        turn.route_after_check,
        {"replay": "replay", "fresh": "cut_old"},
    )
    g.add_edge("replay", END)

    for first, second in zip(BEFORE_SEARCH, BEFORE_SEARCH[1:]):
        g.add_edge(first, second)

    # Fan out: the parallel steps start as soon as plan_search is done...
    for step in PARALLEL:
        g.add_edge(BEFORE_SEARCH[-1], step)

    # ...and review_search starts only when ALL have finished (a list of
    # sources means "wait for all of them"). If the documents gave nothing,
    # the search runs once more before the context is sent.
    g.add_edge(PARALLEL, JOIN)
    g.add_conditional_edges(
        JOIN,
        turn.route_after_search,
        {"retry": "retry_search", "ok": AFTER_SEARCH[0]},
    )
    g.add_edge("retry_search", AFTER_SEARCH[0])

    for first, second in zip(AFTER_SEARCH, AFTER_SEARCH[1:]):
        g.add_edge(first, second)

    g.add_edge("generate", "propose_facts")
    g.add_conditional_edges(
        "propose_facts",
        turn.route_after_propose,
        {"approve": "approve_facts", "end": END},
    )
    g.add_edge("approve_facts", "save_facts")
    g.add_edge("save_facts", END)

    from graph_store import saver

    return g.compile(checkpointer=saver)


# One compiled graph per `turn` module. Normally there is exactly one module,
# so the graph is built once and reused for every question.
_graphs: dict = {}


def get_graph(turn=None):
    """The compiled graph, built once and reused for every question."""

    if turn is None:
        turn = _default_nodes()

    # The nodes' own module dict says which copy of the package they belong to
    key = id(turn.node_generate.__globals__)

    if key not in _graphs:
        _graphs[key] = (turn, build(turn))  # keep `turn` alive so its id is not reused

    return _graphs[key][1]