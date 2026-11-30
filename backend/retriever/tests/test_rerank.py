"""The cross-encoder stage: it re-orders candidates, and never breaks search."""

import pytest

import rerank


class FakeModel:
    """Scores a text by how many words it shares with the query."""

    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def rerank(self, query, documents):
        self.calls.append((query, list(documents)))

        if self.fail:
            raise RuntimeError("model broke")

        words = set(query.lower().split())
        return [float(len(words & set(d.lower().split()))) for d in documents]


@pytest.fixture
def model(monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(rerank, "RERANK_ENABLED", True)
    monkeypatch.setattr(rerank, "get_model", lambda: fake)
    return fake


ITEMS = ["the weather is nice", "cats may live in the flat", "pets and cats allowed in flat"]


def test_best_match_comes_first(model):
    result = rerank.reorder("are pets and cats allowed", ITEMS, lambda text: text)

    assert result[0] == "pets and cats allowed in flat"
    assert result[-1] == "the weather is nice"


def test_ties_keep_the_search_order(model):
    items = ["a x", "b x", "c x"]

    assert rerank.reorder("x", items, lambda text: text) == items


def test_a_failure_keeps_the_search_order(model):
    model.fail = True

    assert rerank.reorder("cats", ITEMS, lambda text: text) == ITEMS


def test_off_means_no_model_call(model, monkeypatch):
    monkeypatch.setattr(rerank, "RERANK_ENABLED", False)

    assert rerank.reorder("cats", ITEMS, lambda text: text) == ITEMS
    assert model.calls == []


def test_one_candidate_needs_no_model(model):
    assert rerank.reorder("cats", ["only"], lambda text: text) == ["only"]
    assert model.calls == []


def test_long_texts_are_cut_before_scoring(model, monkeypatch):
    monkeypatch.setattr(rerank, "RERANK_MAX_CHARS", 10)

    rerank.reorder("q", ["x" * 50, "y"], lambda text: text)

    assert [len(text) for text in model.calls[0][1]] == [10, 1]


def test_message_search_keeps_the_reranked_best(model, monkeypatch):
    """retrieve_messages: all candidates above the threshold are reranked,
    then cut to `limit`."""

    import retrieval

    class Point:
        def __init__(self, n, text):
            self.id = n
            self.vector = {"dense": [1.0]}
            self.payload = {"content": text, "role": "user"}

    points = [Point(1, "weather today"), Point(2, "my cat Momo"), Point(3, "cat food for Momo")]

    class Result:
        pass

    result = Result()
    result.points = points

    monkeypatch.setattr(retrieval.client, "query_points", lambda **kw: result, raising=False)
    monkeypatch.setattr(retrieval, "decrypt", lambda text: text)

    found = retrieval.retrieve_messages(
        "food for my cat Momo", "u1", limit=1,
        vectors={"dense": [1.0], "sparse": {"indices": [], "values": []}},
    )

    assert [item["payload"]["content"] for item in found] == ["cat food for Momo"]
