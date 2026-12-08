"""The LangGraph version of the chat turn: its shape, its routing, its nodes.

The behaviour of a whole turn is covered by test_turn.py / test_grpc.py. This
file checks the graph itself, so a wrong edge or a node that moved out of
turn.py is found here with a clear message.
"""

import asyncio
import logging

import pytest

import repository
import turn
import turn_graph
from common.log import get_request_id, set_request_id
from conftest import drain_background
from models import Message
from turn import Token, Done, run_turn

ALICE = "alice-id"
CHAT = "chat-0001"
QUESTION_ID = "question-0001"

NODES = {
    "check_input", "refuse", "check_replay", "replay", "cut_old", "load_history", "rewrite_question",
    "split_question", "plan_search",
    "retrieve_chat", "retrieve_part", "merge_parts", "assess_care", "emit_context", "save_question", "generate",
    "review_search", "retry_search",
    "propose_facts", "approve_facts", "save_facts", "search_web", "answer_journal",
    "read_tracker", "answer_tracker",
}


# ---------- 1. the shape of the graph ----------

def test_the_graph_has_exactly_the_expected_nodes():
    drawn = turn_graph.get_graph().get_graph()

    assert set(drawn.nodes) - {"__start__", "__end__"} == NODES


def test_the_graph_has_exactly_the_expected_edges():
    drawn = turn_graph.get_graph().get_graph()

    edges = {(e.source, e.target, bool(e.conditional)) for e in drawn.edges}

    assert edges == {
        ("__start__", "check_input", False),
        ("check_input", "refuse", True),
        ("check_input", "check_replay", True),
        ("refuse", "__end__", False),
        ("check_replay", "replay", True),
        ("check_replay", "cut_old", True),
        ("replay", "__end__", False),
        ("cut_old", "read_tracker", True),
        ("read_tracker", "load_history", True),   # not about a number record: ordinary chat
        ("read_tracker", "answer_tracker", True),
        ("read_tracker", "answer_journal", True),   # a journal question the model recognised
        ("answer_tracker", "approve_facts", True),  # a record to approve: pause
        ("answer_tracker", "__end__", True),       # a total, a question, nothing to save
        ("cut_old", "answer_journal", True),
        ("answer_journal", "__end__", False),
        ("load_history", "rewrite_question", False),
        ("rewrite_question", "split_question", False),
        ("split_question", "plan_search", False),
        ("plan_search", "retrieve_chat", False),   # fan out: all three start together
        ("plan_search", "retrieve_part", True),    # one Send per sub-question
        ("plan_search", "assess_care", False),
        ("retrieve_part", "merge_parts", False),
        ("retrieve_chat", "review_search", False),  # join: waits for all three
        ("merge_parts", "review_search", False),
        ("assess_care", "review_search", False),
        ("review_search", "retry_search", True),    # documents gave nothing: once more
        ("review_search", "search_web", True),
        ("retry_search", "search_web", False),
        ("search_web", "emit_context", False),
        ("emit_context", "save_question", False),
        ("save_question", "generate", False),
        ("generate", "propose_facts", False),
        ("propose_facts", "approve_facts", True),  # facts proposed: pause for approval
        ("propose_facts", "__end__", True),        # nothing to propose
        ("approve_facts", "save_facts", False),
        ("save_facts", "__end__", False),
    }


def test_the_question_is_saved_after_both_searches_and_before_the_answer():
    drawn = turn_graph.get_graph().get_graph()
    edges = {(e.source, e.target) for e in drawn.edges}

    # Both searches (and the retry) come before the question is saved
    assert ("retrieve_chat", "review_search") in edges
    assert ("merge_parts", "review_search") in edges
    assert ("review_search", "search_web") in edges
    assert ("retry_search", "search_web") in edges
    assert ("search_web", "emit_context") in edges
    assert ("emit_context", "save_question") in edges
    assert ("save_question", "generate") in edges

    # Nothing reaches save_question or generate except through that chain
    assert {s for s, t in edges if t == "save_question"} == {"emit_context"}
    assert {s for s, t in edges if t == "generate"} == {"save_question"}


def test_the_two_searches_have_no_edge_between_them():
    drawn = turn_graph.get_graph().get_graph()
    edges = {(e.source, e.target) for e in drawn.edges}

    assert ("retrieve_chat", "retrieve_part") not in edges
    assert ("retrieve_part", "retrieve_chat") not in edges


# ---------- 2. routing ----------

def answered(query="hello"):
    return {"query": query, "answer": {"id": "a1", "content": "Hi", "context": []}}


@pytest.mark.parametrize(
    "saved, query, expected",
    [
        (None, "hello", "fresh"),                                  # never seen this id
        ({"query": "hello", "answer": None}, "hello", "fresh"),    # saved, never answered
        (answered("hello"), "something else", "fresh"),            # answered, but the text changed (edit)
        (answered("hello"), "hello", "replay"),                    # answered, same text
    ],
    ids=["no-saved-state", "saved-but-unanswered", "answered-text-changed", "answered-same-text"],
)
def test_route_after_check(saved, query, expected):
    assert turn.replay.route_after_check({"saved": saved, "query": query}) == expected


def test_route_after_check_with_no_saved_key_at_all():
    assert turn.replay.route_after_check({"query": "hello"}) == "fresh"


# ---------- 3. nodes on their own ----------

def test_plan_search_does_not_embed_when_there_are_no_documents(session_factory, doc_search):
    state = {"user_id": ALICE, "query": "hello", "document_ids": []}

    update = asyncio.run(turn.search.node_plan_search(state))

    assert update == {"library": [], "vectors": None}
    assert doc_search.library_calls == [ALICE]  # it did look at the library...
    assert doc_search.embeds == []              # ...and found nothing to embed for


def test_plan_search_embeds_once_when_the_library_has_documents(session_factory, doc_search):
    doc_search.library = [{"document_id": "d1", "filename": "a.pdf"}]
    state = {"user_id": ALICE, "query": "hello", "document_ids": []}

    update = asyncio.run(turn.search.node_plan_search(state))

    assert doc_search.embeds == ["hello"]
    assert update["library"] == doc_search.library
    assert update["vectors"] is not None


def test_plan_search_with_chosen_documents_skips_the_library(session_factory, doc_search):
    state = {"user_id": ALICE, "query": "hello", "document_ids": ["d1"]}

    update = asyncio.run(turn.search.node_plan_search(state))

    assert doc_search.library_calls == []
    assert doc_search.embeds == ["hello"]
    assert update["library"] == []


def hit(message_id, role, content):
    return {"id": message_id, "score": 0.9, "payload": {"role": role, "content": content, "timestamp": None}}


def test_retrieve_chat_drops_messages_already_in_the_history(retrieved):
    retrieved.results = [
        hit("m1", "user", "already in history"),
        hit("m2", "user", "an older message"),
    ]
    state = {
        "user_id": ALICE,
        "conversation_id": CHAT,
        "query": "hello",
        "history": [{"role": "user", "content": "already in history"}],
        "vectors": None,
    }

    update = asyncio.run(turn.search.node_retrieve_chat(state))

    assert [item["id"] for item in update["chat_results"]] == ["m2"]
    # It asked for extra, because the ones in the history are removed again
    assert retrieved.calls[0]["limit"] == turn.search.RETRIEVAL_LIMIT + 1


def test_retrieve_chat_keeps_at_most_the_retrieval_limit(retrieved):
    retrieved.results = [hit(f"m{i}", "user", f"older {i}") for i in range(turn.search.RETRIEVAL_LIMIT + 3)]
    state = {"user_id": ALICE, "conversation_id": CHAT, "query": "hello", "history": [], "vectors": None}

    update = asyncio.run(turn.search.node_retrieve_chat(state))

    assert len(update["chat_results"]) == turn.search.RETRIEVAL_LIMIT


def test_emit_context_sends_chat_messages_first_then_document_excerpts(monkeypatch):
    sent = []
    monkeypatch.setattr(turn.shared, "_writer", lambda: sent.append)
    chat = [hit("m1", "user", "older")]
    docs = [hit("d1", None, "an excerpt")]

    update = asyncio.run(turn.answer.node_emit_context({"chat_results": chat, "doc_results": docs}))

    assert sent == [turn.Context(chat + docs)]
    assert update == {"results": chat + docs}


# ---------- 4. the generate node ----------

@pytest.fixture
def events(monkeypatch):
    """What the nodes send: replaces the LangGraph stream writer with a list."""

    sent = []
    monkeypatch.setattr(turn.shared, "_writer", lambda: sent.append)
    return sent


def generate_state():
    repository.get_or_create_conversation(ALICE, CHAT, "hello")
    repository.add_message(CHAT, "user", "hello", message_id=QUESTION_ID)

    return {
        "user_id": ALICE,
        "conversation_id": CHAT,
        "query": "hello",
        "user_message_id": QUESTION_ID,
        "history": [],
        "chat_results": [],
        "doc_results": [],
        "library": [],
    }


def assistant_rows(db):
    db.expire_all()
    return db.query(Message).filter(Message.role == "assistant").all()


def test_generate_streams_saves_and_ends_with_done(session_factory, db, model, indexed, events):
    state = generate_state()

    update = asyncio.run(turn.answer.node_generate(state))

    assert [e.text for e in events if isinstance(e, Token)] == ["Hel", "lo"]
    assert isinstance(events[-1], Done)
    assert update["answer"] == "Hello"
    assert update["assistant_message_id"] == turn.answer_id_for(QUESTION_ID)
    assert [m.content for m in assistant_rows(db)] == ["Hello"]


def test_generate_failure_saves_nothing_and_sends_no_done(session_factory, db, model, indexed, events):
    model.tokens = ["a", "b", "c"]
    model.fail_after = 1
    state = generate_state()

    with pytest.raises(RuntimeError):
        asyncio.run(turn.answer.node_generate(state))

    assert assistant_rows(db) == []
    assert not any(isinstance(e, Done) for e in events)
    assert model.closed is True


def test_generate_cancelled_mid_stream_saves_the_partial_answer_once(session_factory, db, model, indexed, events):
    model.tokens = ["a", "b", "c", "d"]
    model.block_after = 2  # writes "a", "b", then waits until it is stopped
    state = generate_state()

    async def scenario():
        task = asyncio.create_task(turn.answer.node_generate(state))

        while len([e for e in events if isinstance(e, Token)]) < 2:
            await asyncio.sleep(0.01)

        task.cancel()  # the stop button

        with pytest.raises(asyncio.CancelledError):
            await task

        await drain_background()

    asyncio.run(scenario())

    rows = assistant_rows(db)
    assert [m.content for m in rows] == ["ab"]            # saved exactly once
    assert rows[0].id == turn.answer_id_for(QUESTION_ID)
    assert model.closed is True
    assert not any(isinstance(e, Done) for e in events)   # a stopped turn never says "done"


def test_generate_cancelled_before_any_token_saves_no_empty_answer(session_factory, db, model, indexed, events):
    model.block_after = 0
    state = generate_state()

    async def scenario():
        task = asyncio.create_task(turn.answer.node_generate(state))

        while not model.calls:
            await asyncio.sleep(0.01)

        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task

        await drain_background()

    asyncio.run(scenario())

    assert assistant_rows(db) == []


# ---------- 5. compiled once ----------

def test_the_graph_is_compiled_once():
    assert turn_graph.get_graph() is turn_graph.get_graph()


def test_run_turn_uses_the_same_compiled_graph_as_get_graph():
    assert turn_graph.get_graph(turn.run._graph_nodes()) is turn_graph.get_graph()


# ---------- 6. chat results and document excerpts stay apart ----------

def test_run_turn_gives_the_model_chat_results_and_document_excerpts_separately(
    session_factory, model, indexed, retrieved, doc_search
):
    chat_hit = hit("m1", "user", "an older message")
    doc_hit = {
        "id": "chunk-1",
        "score": 0.8,
        "payload": {
            "role": None, "content": "from the file", "timestamp": None,
            "document_id": "d1", "filename": "a.pdf", "chunk_index": 0,
            "section_title": "Intro", "page": 1,
        },
    }
    retrieved.results = [chat_hit]
    doc_search.library = [{"document_id": "d1", "filename": "a.pdf"}]
    doc_search.results = [doc_hit]

    async def scenario():
        events = [event async for event in run_turn(ALICE, CHAT, "hello")]
        await drain_background()
        return events

    events = asyncio.run(scenario())

    call = model.calls[0]
    assert call["context"] == [chat_hit]            # chat messages only
    assert call["documents"] == [doc_hit]           # excerpts in their own argument
    assert call["available_documents"] == ["a.pdf"]

    # The client still gets both in ONE Context event, chat first
    assert events[0].results == [chat_hit, doc_hit]


# ---------- 7. the two searches run at the same time ----------

def test_chat_search_and_document_search_really_run_in_parallel(
    session_factory, model, indexed, retrieved, doc_search, monkeypatch
):
    import threading

    # Each search waits for the other one. If the graph ran them one after the
    # other, the first would time out alone (and its error is swallowed, like
    # any search failure), so `met` would stay short.
    barrier = threading.Barrier(2, timeout=3)
    met = []

    def meet(name):
        barrier.wait()
        met.append(name)

    chat_search = retrieved.__call__
    original_docs = doc_search.retrieve_document_chunks

    def chat(**kwargs):
        meet("chat")
        return chat_search(**kwargs)

    def docs(**kwargs):
        meet("docs")
        return original_docs(**kwargs)

    monkeypatch.setattr(turn.memory, "retrieve_messages", chat)
    monkeypatch.setattr(turn.search.doc_retrieval, "retrieve_document_chunks", docs)

    async def scenario():
        events = [
            event async for event in run_turn(ALICE, CHAT, "hello", document_ids=["d1"])
        ]
        await drain_background()
        return events

    events = asyncio.run(scenario())

    assert sorted(met) == ["chat", "docs"]
    assert events[-1].answer == "Hello"


def test_parallel_searches_still_share_one_embedding_and_one_context_event(
    session_factory, model, indexed, retrieved, doc_search
):
    chat_hit = hit("m1", "user", "an older message")
    doc_hit = hit("d1", None, "an excerpt")
    retrieved.results = [chat_hit]
    doc_search.results = [doc_hit]

    async def scenario():
        events = [
            event async for event in run_turn(ALICE, CHAT, "hello", document_ids=["d1"])
        ]
        await drain_background()
        return events

    events = asyncio.run(scenario())

    assert doc_search.embeds == ["hello"]                       # embedded once
    assert [type(e).__name__ for e in events].count("Context") == 1
    assert events[0].results == [chat_hit, doc_hit]             # chat first, then documents


# ---------- 8. one log line per node ----------

class NodeLogs(logging.Filter):
    """Collects the node log lines together with the request id that was
    active at the moment each line was written."""

    def __init__(self):
        super().__init__()
        self.lines = []

    def filter(self, record):
        if record.getMessage().startswith("node="):
            self.lines.append((record.getMessage(), get_request_id()))

        return True


@pytest.fixture
def node_logs():
    logs = NodeLogs()
    logger = logging.getLogger("turn")
    previous = (logger.level, logger.disabled, logging.root.manager.disable)

    # Make sure the lines reach the filter even if something else in the test
    # run turned this logger (or all logging) down or off.
    logging.disable(logging.NOTSET)
    logger.disabled = False
    logger.setLevel(logging.INFO)
    logger.addFilter(logs)

    yield logs

    logger.removeFilter(logs)
    logger.setLevel(previous[0])
    logger.disabled = previous[1]
    logging.disable(previous[2])


def node_names(logs):
    return [line.split()[0].removeprefix("node=") for line, _ in logs.lines]


def test_a_fresh_turn_logs_one_line_per_node(session_factory, model, indexed, retrieved, node_logs):
    async def scenario():
        await collect_all()
        await drain_background()

    asyncio.run(scenario())

    names = node_names(node_logs)

    assert names[:8] == [
        "check_input", "check_replay", "cut_old", "read_tracker", "load_history", "rewrite_question",
        "split_question", "plan_search",
    ]
    # any order: they run together (a plain question is one retrieve_part)
    assert set(names[8:11]) == {"retrieve_chat", "retrieve_part", "assess_care"}
    assert names[11] == "merge_parts"
    assert names[12:] == [
        "review_search", "search_web", "emit_context", "save_question", "generate", "propose_facts",
    ]


def test_a_replayed_turn_logs_only_the_check_and_the_replay(session_factory, model, indexed, retrieved, node_logs):
    async def scenario():
        await collect_all(user_message_id=QUESTION_ID)
        await drain_background()
        node_logs.lines.clear()
        await collect_all(user_message_id=QUESTION_ID)

    asyncio.run(scenario())

    assert node_names(node_logs) == ["check_input", "check_replay", "replay"]
    assert len(model.calls) == 1


def test_the_request_id_reaches_every_node(session_factory, model, indexed, retrieved, node_logs):
    async def scenario():
        set_request_id("req-abc123")
        await collect_all()
        await drain_background()

    asyncio.run(scenario())

    assert len(node_logs.lines) == 18
    assert {rid for _, rid in node_logs.lines} == {"req-abc123"}


def test_node_logs_have_milliseconds_and_never_the_question_or_the_answer(
    session_factory, model, indexed, retrieved, node_logs
):
    async def scenario():
        await collect_all(query="my secret question")
        await drain_background()

    asyncio.run(scenario())

    assert len(node_logs.lines) == 18  # a loop over nothing would pass without checking anything

    for line, _ in node_logs.lines:
        assert " ms=" in line and line.split(" ms=")[1].isdigit()
        assert "secret" not in line and "Hello" not in line


def test_a_stopped_turn_still_logs_the_generate_node(session_factory, model, indexed, events, node_logs):
    model.tokens = ["a", "b", "c"]
    model.block_after = 1
    state = generate_state()

    async def scenario():
        task = asyncio.create_task(turn.answer.node_generate(state))

        while not events:
            await asyncio.sleep(0.01)

        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task

        await drain_background()

    asyncio.run(scenario())

    assert node_names(node_logs) == ["generate"]


async def collect_all(query="hello", user_message_id=None):
    return [
        event
        async for event in run_turn(ALICE, CHAT, query, user_message_id=user_message_id)
    ]

# ---------- 5. a real two-part run ----------

def _doc_hit(document, index):
    return {"id": f"{document}-{index}", "score": 0.5, "payload": {
        "document_id": document, "chunk_index": index, "filename": f"{document}.pdf", "content": f"text {document} {index}",
    }}


def _two_part_run(monkeypatch, doc_search, by_docs):
    """Plan two parts (one per document); retrieval answers by the document ids asked for."""

    async def planned(query, names):
        return '{"parts": [{"question": "leave in A", "doc": 1}, {"question": "leave in B", "doc": 2}]}'

    def retrieve(**kwargs):
        return list(by_docs.get(tuple(kwargs["document_ids"] or ()), []))

    monkeypatch.setattr(turn.planning, "_ask_planner", planned)
    monkeypatch.setattr(turn.search.doc_retrieval, "retrieve_document_chunks", retrieve)


def test_a_two_part_turn_runs_both_parts_and_merges_them_once(
    session_factory, model, indexed, retrieved, doc_search, node_logs, monkeypatch
):
    _two_part_run(monkeypatch, doc_search, {
        ("d1",): [_doc_hit("d1", 0), _doc_hit("d1", 1)],
        ("d2",): [],
    })

    async def scenario():
        events = [e async for e in run_turn(
            ALICE, CHAT, "compare the leave policy in these two documents", document_ids=["d1", "d2"])]
        await drain_background()
        return events

    asyncio.run(scenario())

    names = node_names(node_logs)

    assert names.count("retrieve_part") == 2 and names.count("merge_parts") == 1
    assert names.index("merge_parts") > max(i for i, n in enumerate(names) if n == "retrieve_part")
    assert model.calls[0]["empty_parts"] == ["leave in B"]
    assert [d["payload"]["chunk_index"] for d in model.calls[0]["documents"]] == [0, 1]


def test_a_two_part_turn_merges_round_robin(
    session_factory, model, indexed, retrieved, doc_search, monkeypatch
):
    _two_part_run(monkeypatch, doc_search, {
        ("d1",): [_doc_hit("d1", 0), _doc_hit("d1", 1)],
        ("d2",): [_doc_hit("d2", 0), _doc_hit("d2", 1)],
    })

    asyncio.run(collect_two_part())

    ids = [(d["payload"]["document_id"], d["payload"]["chunk_index"]) for d in model.calls[0]["documents"]]

    assert ids == [("d1", 0), ("d2", 0), ("d1", 1), ("d2", 1)]
    assert "empty_parts" not in model.calls[0]


async def collect_two_part():
    events = [e async for e in run_turn(
        ALICE, CHAT, "compare the leave policy in these two documents", document_ids=["d1", "d2"])]
    await drain_background()
    return events


def test_empty_parts_are_not_sent_after_the_retry_found_excerpts(
    session_factory, model, indexed, retrieved, doc_search, node_logs, monkeypatch
):
    _two_part_run(monkeypatch, doc_search, {
        ("d1",): [], ("d2",): [],
        ("d1", "d2"): [_doc_hit("d1", 3)],  # only the whole-question retry finds something
    })

    asyncio.run(collect_two_part())

    assert "retry_search" in node_names(node_logs)
    assert [d["payload"]["chunk_index"] for d in model.calls[0]["documents"]] == [3]
    assert "empty_parts" not in model.calls[0]
