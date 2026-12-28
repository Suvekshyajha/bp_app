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
    monkeypatch.setattr(rerank, "RERANK_PROVIDER", "local")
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


def test_a_text_is_also_scored_with_what_it_is_part_of(model):
    """Both say the same; only the source tells which lamp it is about."""

    items = [("old lamp two", "warranty is 2 years"), ("new lamp three", "warranty is 3 years")]
    result = rerank.reorder("warranty of lamp three", items, lambda one: one[1], lambda one: one[0])

    assert result[0][0] == "new lamp three" and len(model.calls) == 1
    assert rerank.reorder("warranty of lamp three", items, lambda one: one[1], lambda one: "") == items
    assert len(model.calls[-1][1]) == 2  # nothing known: not scored twice

    model.fail = True
    assert rerank.reorder("lamp three", items, lambda one: one[1], lambda one: one[0]) == items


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


# ---------- Cohere ----------

import logging  # noqa: E402

import httpx  # noqa: E402


class FakeCohere:
    """Stands in for httpx.post: records each call, answers as scripted."""

    def __init__(self):
        self.calls = []
        self.status = 200
        self.headers = {}
        self.error = None

    def __call__(self, url, headers, json, timeout):
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})

        if self.error:
            raise self.error

        if self.status != 200:
            return httpx.Response(self.status, headers=self.headers,
                                  text="echo: " + " ".join(json["documents"]))

        # Same word-overlap scoring as FakeModel, returned best first like Cohere
        words = set(json["query"].lower().split())
        results = [
            {"index": i, "relevance_score": len(words & set(d.lower().split())) / 10}
            for i, d in enumerate(json["documents"])
        ]
        results.sort(key=lambda r: -r["relevance_score"])
        return httpx.Response(200, json={"results": results})


@pytest.fixture
def cohere(monkeypatch):
    fake = FakeCohere()
    monkeypatch.setattr(rerank, "RERANK_ENABLED", True)
    monkeypatch.setattr(rerank, "RERANK_PROVIDER", "cohere")
    monkeypatch.setattr(rerank, "RERANK_MODEL", "rerank-v4.0-fast")
    monkeypatch.setattr(rerank, "COHERE_API_KEY", "test-key")
    monkeypatch.setattr(rerank, "_paused_until", 0.0)
    monkeypatch.setattr(httpx, "post", fake)
    return fake


def test_cohere_orders_by_its_scores(cohere):
    result = rerank.reorder("are pets and cats allowed", ITEMS, lambda text: text)

    assert result[0] == "pets and cats allowed in flat"
    assert result[-1] == "the weather is nice"


def test_cohere_gets_the_model_key_and_cut_texts(cohere, monkeypatch):
    monkeypatch.setattr(rerank, "RERANK_MAX_CHARS", 5)

    rerank.scores("cats", ["abcdefghij", "klmnopqrst"])

    [call] = cohere.calls
    assert call["url"] == rerank.COHERE_RERANK_URL
    assert call["headers"] == {"Authorization": "Bearer test-key"}
    assert call["json"] == {"model": "rerank-v4.0-fast", "query": "cats",
                            "documents": ["abcde", "klmno"]}
    assert call["timeout"] == rerank.RERANK_TIMEOUT_SECONDS


def test_cohere_errors_keep_the_order_and_log_no_text(cohere, caplog):
    cohere.status = 500

    with caplog.at_level(logging.WARNING, logger="rerank"):
        assert rerank.reorder("cats", ITEMS, lambda text: text) == ITEMS

    assert "HTTP 500" in caplog.text
    assert "weather" not in caplog.text and "cats" not in caplog.text


def test_a_timeout_keeps_the_order(cohere):
    cohere.error = httpx.ReadTimeout("slow")

    assert rerank.reorder("cats", ITEMS, lambda text: text) == ITEMS


def test_a_rate_limit_pauses_further_calls(cohere):
    cohere.status = 429
    cohere.headers = {"retry-after": "30"}

    assert rerank.reorder("cats", ITEMS, lambda text: text) == ITEMS
    assert rerank.reorder("cats", ITEMS, lambda text: text) == ITEMS

    assert len(cohere.calls) == 1  # the second question did not call Cohere


def test_a_missing_score_keeps_the_order(cohere, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(
        200, json={"results": [{"index": 2, "relevance_score": 0.9}]}))

    assert rerank.reorder("cats", ITEMS, lambda text: text) == ITEMS


def test_no_key_means_no_call(cohere, monkeypatch):
    monkeypatch.setattr(rerank, "COHERE_API_KEY", "")

    assert rerank.reorder("cats", ITEMS, lambda text: text) == ITEMS
    assert cohere.calls == []


def test_cohere_needs_no_model_at_start_up(cohere, monkeypatch):
    monkeypatch.setattr(rerank, "get_model", lambda: pytest.fail("loaded the local model"))

    rerank.warm_up()

    assert cohere.calls == []  # no quota spent at start up
