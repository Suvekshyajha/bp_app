"""The sub-question planner: split_question, the parallel parts and their merge."""

import operator
from typing import Annotated, TypedDict

import pytest
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send


# ---------- 1. the LangGraph behaviour the design depends on ----------

@pytest.mark.asyncio
async def test_a_list_join_waits_for_send_branches_and_a_static_sibling():
    class S(TypedDict, total=False):
        n: int
        got: Annotated[list, operator.add]
        joined: list

    runs = []
    merges = []

    async def plan(state):
        return {}

    async def part(state):
        return {"got": [state["part"]]}

    async def merge(state):
        merges.append(sorted(state["got"], key=str))
        return {}

    async def sibling(state):
        return {"got": ["sibling"]}

    async def join(state):
        runs.append(sorted(state["got"], key=str))
        return {}

    g = StateGraph(S)
    for name, fn in (("plan", plan), ("part", part), ("merge", merge), ("sibling", sibling), ("join", join)):
        g.add_node(name, fn)
    g.add_edge(START, "plan")
    g.add_edge("plan", "sibling")
    g.add_conditional_edges("plan", lambda s: [Send("part", {**s, "part": i}) for i in range(3)], ["part"])
    g.add_edge("part", "merge")
    g.add_edge(["sibling", "merge"], "join")
    g.add_edge("join", END)

    await g.compile().ainvoke({"n": 1})

    assert len(merges) == 1  # once for all the parts, not once per part
    assert runs == [[0, 1, 2, "sibling"]]


# ---------- 2. the planner and its parts ----------

import doc_summary  # noqa: E402
import llm  # noqa: E402
from turn import planning, search  # noqa: E402

ALICE = "alice-id"
DOC_A, DOC_B = "doc-a", "doc-b"
COMPARE = "compare the leave policy in these two documents"


def chosen(query=COMPARE, ids=(DOC_A, DOC_B)):
    return {"user_id": ALICE, "query": query, "search_query": query, "document_ids": list(ids), "history": []}


@pytest.fixture
def planner(monkeypatch):
    """A fake planner: set .reply to the text (or an exception) it returns."""

    class Fake:
        reply = '{"parts": [{"question": "leave policy", "doc": 1}, {"question": "leave policy", "doc": 2}]}'
        calls = 0

    fake = Fake()

    async def ask(query, names):
        fake.calls += 1

        if isinstance(fake.reply, Exception):
            raise fake.reply

        return fake.reply

    monkeypatch.setattr(planning, "_ask_planner", ask)
    return fake


@pytest.mark.asyncio
async def test_compare_two_documents_makes_two_parts(planner):
    result = await planning.node_split_question(chosen())

    assert [p["document_ids"] for p in result["parts"]] == [[DOC_A], [DOC_B]]
    assert all(p["question"] and p["label"] for p in result["parts"])


@pytest.mark.asyncio
async def test_planner_ids_are_checked(planner):
    planner.reply = '{"parts": [{"question": "a", "doc": 1}, {"question": "b", "doc": 7}, {"question": "c", "doc": 2}]}'

    result = await planning.node_split_question(chosen())

    assert [p["document_ids"] for p in result["parts"]] == [[DOC_A], [DOC_B]]


@pytest.mark.asyncio
async def test_a_real_id_instead_of_a_number_is_dropped(planner):
    planner.reply = '{"parts": [{"question": "a", "doc": "doc-a"}, {"question": "b", "doc": 2}]}'

    result = await planning.node_split_question(chosen())

    assert result["parts"] == []  # one valid part is no plan


@pytest.mark.asyncio
async def test_plain_question_makes_no_llm_call(planner):
    result = await planning.node_split_question(chosen("what is the notice period?"))

    assert planner.calls == 0 and result["parts"] == []


@pytest.mark.asyncio
async def test_one_document_makes_no_llm_call(planner):
    result = await planning.node_split_question(chosen(ids=[DOC_A]))

    assert planner.calls == 0 and result["parts"] == []


@pytest.mark.asyncio
async def test_library_documents_count_as_in_scope(planner, monkeypatch):
    async def library(user_id):
        return [{"document_id": DOC_A, "filename": "a.pdf"}, {"document_id": DOC_B, "filename": "b.pdf"}]

    monkeypatch.setattr(search, "_list_library", library)

    result = await planning.node_split_question({**chosen(ids=[])})

    assert planner.calls == 1 and len(result["parts"]) == 2
    assert result["library"][0]["document_id"] == DOC_A


@pytest.mark.parametrize(
    "reply",
    [RuntimeError("boom"), "not json", '{"parts": []}', '{"parts": "x"}',
     '{"parts": [' + ",".join(['{"question": "q", "doc": 1}'] * 5) + "]}"],
)
@pytest.mark.asyncio
async def test_planner_failure_falls_back(planner, reply):
    planner.reply = reply

    result = await planning.node_split_question(chosen())

    assert result["parts"] == []

    sends = planning.route_parts({**chosen(), **result})
    assert len(sends) == 1 and sends[0].arg["part"]["question"] == COMPARE
    assert sends[0].arg["part"]["document_ids"] == [DOC_A, DOC_B]


def test_route_parts_without_a_plan_uses_the_whole_library():
    sends = planning.route_parts({"user_id": ALICE, "query": "q", "document_ids": []})

    assert len(sends) == 1 and sends[0].node == "retrieve_part"
    assert sends[0].arg["part"]["document_ids"] is None


@pytest.fixture
def retrieval(monkeypatch):
    class Fake:
        pass

    fake = Fake()
    fake.calls, fake.embeds = [], []

    async def retrieve(vectors, user_id, document_ids, limit, query=None, min_similarity=None):
        fake.calls.append({"document_ids": document_ids, "limit": limit, "query": query})
        return []

    async def embed(query):
        fake.embeds.append(query)
        return {"dense": [1.0]}

    monkeypatch.setattr(search, "_retrieve_documents", retrieve)
    monkeypatch.setattr(search, "_embed", embed)
    return fake


def hit(document, index, text="text"):
    return {"id": f"{document}-{index}", "score": 0.5,
            "payload": {"document_id": document, "chunk_index": index, "filename": f"{document}.pdf", "content": text}}


def part_state(parts, index, extra=None):
    return {"user_id": ALICE, "query": "q", "document_ids": [DOC_A, DOC_B], "library": [],
            "vectors": {"dense": [0.0]}, "parts": parts, "part": parts[index],
            "part_index": index, "part_total": len(parts), **(extra or {})}


PARTS = [
    {"question": "leave in A", "document_ids": [DOC_A], "label": "leave in A"},
    {"question": "leave in B", "document_ids": [DOC_B], "label": "leave in B"},
]


@pytest.mark.asyncio
async def test_parts_retrieve_independently(retrieval):
    for i in (0, 1):
        await planning.node_retrieve_part(part_state(PARTS, i))

    assert [c["document_ids"] for c in retrieval.calls] == [[DOC_A], [DOC_B]]
    assert [c["query"] for c in retrieval.calls] == ["leave in A", "leave in B"]
    assert retrieval.embeds == ["leave in A", "leave in B"]  # each part is embedded once
    assert all(c["limit"] == max(3, search.DOCUMENT_CONTEXT_LIMIT // 2) for c in retrieval.calls)


@pytest.mark.asyncio
async def test_a_single_part_reuses_the_shared_embedding(retrieval):
    one = [{"question": "q", "document_ids": None, "label": "q"}]

    await planning.node_retrieve_part(part_state(one, 0, {"library": [{"document_id": DOC_A}]}))

    assert retrieval.embeds == [] and retrieval.calls[0]["document_ids"] is None
    assert retrieval.calls[0]["limit"] == search.DOCUMENT_CONTEXT_LIMIT


@pytest.mark.asyncio
async def test_no_documents_means_no_search(retrieval):
    one = [{"question": "q", "document_ids": None, "label": "q"}]

    result = await planning.node_retrieve_part(part_state(one, 0))

    assert retrieval.calls == [] and result["part_results"][0]["results"] == []


@pytest.mark.asyncio
async def test_a_failing_part_is_not_fatal(retrieval, monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("x")

    monkeypatch.setattr(search, "_embed", boom)

    result = await planning.node_retrieve_part(part_state(PARTS, 0))

    assert result["part_results"][0]["results"] == []


async def merged(results_by_part):
    state = {
        "parts": PARTS,
        "part_results": [
            {"index": i, "label": PARTS[i]["label"], "results": r} for i, r in enumerate(results_by_part)
        ],
    }
    return await planning.node_merge_parts(state)


@pytest.mark.asyncio
async def test_merge_is_round_robin_and_deduped():
    a = [hit(DOC_A, 0), hit(DOC_A, 1), hit(DOC_A, 2)]
    b = [hit(DOC_B, 0), hit(DOC_A, 1)]  # the second is the same chunk as A's

    result = await merged([a, b])

    ids = [(r["payload"]["document_id"], r["payload"]["chunk_index"]) for r in result["doc_results"]]

    assert ids == [(DOC_A, 0), (DOC_B, 0), (DOC_A, 1), (DOC_A, 2)]
    assert result["empty_parts"] == []
    assert result["doc_results"][0]["payload"]["part"] == "leave in A"


@pytest.mark.asyncio
async def test_merge_arrival_order_does_not_matter():
    state = {
        "parts": PARTS,
        "part_results": [
            {"index": 1, "label": "leave in B", "results": [hit(DOC_B, 0)]},
            {"index": 0, "label": "leave in A", "results": [hit(DOC_A, 0)]},
        ],
    }

    result = await planning.node_merge_parts(state)

    assert [r["payload"]["document_id"] for r in result["doc_results"]] == [DOC_A, DOC_B]


@pytest.mark.asyncio
async def test_a_single_part_is_passed_through_untouched():
    items = [{"id": "summary"}, hit(DOC_A, 0)]
    one = [{"question": "q", "document_ids": [DOC_A], "label": "q"}]

    result = await planning.node_merge_parts(
        {"parts": one, "part_results": [{"index": 0, "label": "q", "results": items}]}
    )

    assert result == {"doc_results": items, "empty_parts": []}


@pytest.mark.asyncio
async def test_empty_part_reported():
    result = await merged([[hit(DOC_A, 0)], []])

    assert result["empty_parts"] == ["leave in B"]

    block = llm.build_document_block(result["doc_results"], empty_parts=result["empty_parts"])

    assert "nothing was found for" in block.lower() and "leave in B" in block


def test_build_messages_tells_the_model_about_empty_parts():
    messages = llm.build_messages("q", [], [], [hit(DOC_A, 0)], empty_parts=["leave in B"])

    assert "nothing was found for" in messages[-1]["content"].lower()


def test_the_excerpt_says_which_part_it_answers():
    item = hit(DOC_A, 0)
    item["payload"]["part"] = "leave in A"

    assert "leave in A" in llm.build_document_block([item])


def test_budget_keeps_every_part():
    long = "x" * 400
    docs = []

    for i in range(3):
        for part, document in (("leave in A", DOC_A), ("leave in B", DOC_B)):
            item = hit(document, i, long)
            item["payload"]["part"] = part
            docs.append(item)

    block = llm.build_document_block(docs, 500)

    assert "leave in A" in block and "leave in B" in block
    assert len(block) <= 700


@pytest.mark.asyncio
async def test_whole_document_summary_still_works(retrieval, monkeypatch):
    async def whole(user_id, document_ids):
        retrieval.whole = list(document_ids)
        return [{"id": "summary"}]

    monkeypatch.setattr(doc_summary, "whole_document_context", whole)
    one = [{"question": "summarize this", "document_ids": [DOC_A], "label": "q"}]

    result = await planning.node_retrieve_part(
        part_state(one, 0, {"query": "summarize this", "document_ids": [DOC_A]})
    )

    assert result["part_results"][0]["results"] == [{"id": "summary"}]
    assert retrieval.whole == [DOC_A] and retrieval.calls == []
