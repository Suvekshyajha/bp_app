"""Cohere rerank and the web search services are counted per service and cut off when they keep failing."""

import asyncio
import types

import httpx
import pytest

import rerank
from common import resilience
from websearch import providers


def seen(name):
    return resilience.snapshot()["providers"][name]


# ---------- Web search ----------

@pytest.mark.parametrize("url, name", [
    ("https://api.tavily.com/search", "tavily"),
    ("https://api.exa.ai/search", "exa"),
    ("https://en.wikipedia.org/w/api.php", "wikipedia"),
    ("https://api.duckduckgo.com/", "duckduckgo"),
])
def test_each_service_is_counted_under_its_own_name(url, name):
    assert providers._service(url) == name


def test_a_failing_service_is_counted_apart_from_the_ones_that_answer(monkeypatch):
    def handler(request):
        if request.url.host == "api.tavily.com":
            return httpx.Response(500)

        return httpx.Response(200, json={})

    monkeypatch.setattr(providers, "_transport", httpx.MockTransport(handler))
    monkeypatch.setenv("TAVILY_API_KEY", "k")
    monkeypatch.delenv("EXA_API_KEY", raising=False)

    found = asyncio.run(providers.search("a question"))

    assert found == [[], [], []]  # nothing found, nothing raised
    assert seen("tavily")["ops"]["search"]["outcomes"] == {"server": 1}
    assert seen("wikipedia")["ops"]["search"]["outcomes"] == {"ok": 1}
    assert seen("duckduckgo")["ops"]["search"]["outcomes"] == {"ok": 1}


def test_a_service_that_keeps_failing_is_not_called_again_for_a_while(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request.url.host)

        return httpx.Response(503)

    monkeypatch.setattr(providers, "_transport", httpx.MockTransport(handler))
    monkeypatch.setenv("TAVILY_API_KEY", "k")
    monkeypatch.setenv("TAVILY_BREAKER_FAILURES", "2")
    monkeypatch.delenv("EXA_API_KEY", raising=False)

    for _ in range(4):
        asyncio.run(providers.search("a question"))

    assert calls.count("api.tavily.com") == 2 and seen("tavily")["breaker"]["state"] == "open"
    assert seen("tavily")["ops"]["search"]["outcomes"]["refused"] == 2


# ---------- Cohere rerank ----------

@pytest.fixture
def cohere(monkeypatch):
    monkeypatch.setattr(rerank, "COHERE_API_KEY", "k")
    monkeypatch.setattr(rerank, "_paused_until", 0.0)
    sent = []

    def use(*statuses):
        script = list(statuses)

        def post(url, **options):
            sent.append(url)
            status = script.pop(0) if script else 200
            body = {"results": [{"index": 0, "relevance_score": 0.9}, {"index": 1, "relevance_score": 0.1}]}

            return types.SimpleNamespace(status_code=status, headers={}, json=lambda: body)

        monkeypatch.setattr(httpx, "post", post)

        return sent

    return use


def test_a_rerank_is_counted_under_cohere(cohere):
    cohere()

    assert rerank._cohere_scores("q", ["a", "b"]) == [0.9, 0.1]
    assert seen("cohere")["ops"]["rerank"]["outcomes"] == {"ok": 1}


def test_a_failing_cohere_keeps_the_search_order_and_is_then_left_alone(cohere, monkeypatch):
    monkeypatch.setenv("COHERE_BREAKER_FAILURES", "2")
    sent = cohere(500, 500, 500)

    assert [rerank._cohere_scores("q", ["a", "b"]) for _ in range(3)] == [None, None, None]
    assert len(sent) == 2 and seen("cohere")["breaker"]["state"] == "open"
