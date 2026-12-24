"""The numbers shown at /metrics and /metrics.json (common.metrics)."""

import json
import socket
import types
import urllib.error
import urllib.request

import pytest

from common import metrics, resilience, usage


@pytest.fixture(autouse=True)
def no_tokens():
    usage.reset()
    yield
    usage.reset()


@pytest.fixture
def server():
    started = metrics.serve("127.0.0.1", 0)
    yield started
    started.shutdown()
    started.server_close()


def get(running, path, token=None, data=None):
    request = urllib.request.Request(f"http://127.0.0.1:{running.server_address[1]}{path}", data=data)

    if token is not None:
        request.add_header("Authorization", f"Bearer {token}")

    try:
        with urllib.request.urlopen(request, timeout=5) as reply:
            return reply.status, reply.read().decode(), reply.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode(), error.headers


def some_traffic():
    groq = resilience.provider("groq")

    with groq.call_sync("chat"):
        pass

    cache = resilience.cache("embed_query", 4, 60.0)
    cache.put("k", 1)
    cache.get("k")
    cache.get("other")
    usage.record("answer", "m1", types.SimpleNamespace(prompt_tokens=10, completion_tokens=5))


# ---------- The text ----------

def test_the_text_shows_calls_durations_slots_breaker_caches_and_tokens():
    some_traffic()

    text = metrics.render()

    for line in (
        'infomate_provider_calls_total{provider="groq",op="chat",outcome="ok"} 1',
        'infomate_provider_call_seconds_bucket{provider="groq",op="chat",le="0.1"} 1',
        'infomate_provider_call_seconds_bucket{provider="groq",op="chat",le="60"} 1',
        'infomate_provider_call_seconds_bucket{provider="groq",op="chat",le="+Inf"} 1',
        'infomate_provider_call_seconds_count{provider="groq",op="chat"} 1',
        'infomate_provider_in_flight{provider="groq"} 0',
        'infomate_provider_concurrency_limit{provider="groq"} 8',
        'infomate_provider_breaker_state{provider="groq"} 0',
        'infomate_cache_hits_total{cache="embed_query"} 1',
        'infomate_cache_misses_total{cache="embed_query"} 1',
        'infomate_model_tokens_total{step="answer",model="m1",kind="prompt"} 10',
        'infomate_model_tokens_total{step="answer",model="m1",kind="completion"} 5',
        'infomate_model_calls_total{step="answer",model="m1"} 1',
        "# TYPE infomate_provider_call_seconds histogram",
        "# TYPE infomate_provider_calls_total counter",
    ):
        assert line in text.splitlines(), line

    assert text.endswith("\n")


def test_the_buckets_add_up_as_prometheus_wants_them():
    groq = resilience.provider("groq")

    for _ in range(3):
        with groq.call_sync("chat"):
            pass

    buckets = [
        int(line.rsplit(" ", 1)[1]) for line in metrics.render().splitlines()
        if line.startswith("infomate_provider_call_seconds_bucket") and 'op="chat"' in line
    ]

    assert buckets == sorted(buckets) and buckets[-1] == 3 and len(buckets) == len(resilience.BUCKETS) + 1


def test_an_open_breaker_shows_as_1_and_failures_by_kind(monkeypatch):
    monkeypatch.setenv("GEMINI_BREAKER_FAILURES", "1")

    with pytest.raises(OSError):
        with resilience.provider("gemini").call_sync("embed"):
            raise ConnectionError("down")

    text = metrics.render().splitlines()

    assert 'infomate_provider_breaker_state{provider="gemini"} 1' in text
    assert 'infomate_provider_calls_total{provider="gemini",op="embed",outcome="connection"} 1' in text


def test_a_label_is_escaped():
    assert metrics._label('a"b\\c\nd') == 'a\\"b\\\\c d'


def test_nothing_yet_is_a_valid_page_with_no_numbers():
    text = metrics.render()

    assert "# TYPE infomate_provider_calls_total counter" in text
    assert not [line for line in text.splitlines() if line.startswith("infomate_provider")]


def test_the_json_view_has_the_same_numbers():
    some_traffic()

    seen = metrics.snapshot()

    assert seen["providers"]["groq"]["ops"]["chat"]["outcomes"] == {"ok": 1}
    assert seen["caches"]["embed_query"]["hits"] == 1
    assert seen["tokens"] == [{"step": "answer", "model": "m1", "calls": 1, "prompt": 10, "completion": 5}]


# ---------- Over HTTP ----------

def test_the_metrics_page_is_served_as_prometheus_text(server):
    some_traffic()

    status, body, headers = get(server, "/metrics")

    assert status == 200 and headers["Content-Type"].startswith("text/plain")
    assert 'infomate_provider_calls_total{provider="groq",op="chat",outcome="ok"} 1' in body
    assert headers["Cache-Control"] == "no-store"


def test_the_json_page_is_json(server):
    some_traffic()

    status, body, headers = get(server, "/metrics.json")

    assert status == 200 and headers["Content-Type"] == "application/json"
    assert json.loads(body)["providers"]["groq"]["limit"] == 8


def test_the_dashboard_is_a_page_without_numbers_that_asks_for_them(server):
    some_traffic()

    for path in ("/", "/dashboard"):
        status, body, headers = get(server, path)

        assert status == 200 and headers["Content-Type"] == "text/html; charset=utf-8"
        assert "<title>InfoMate" in body and "metrics.json" in body
        assert "default-src 'none'" in headers["Content-Security-Policy"] and headers["X-Content-Type-Options"] == "nosniff"
        assert "infomate_provider_calls_total" not in body and 'provider="groq"' not in body


def test_the_dashboard_needs_no_outside_files():
    page = metrics.DASHBOARD.read_text(encoding="utf-8")

    assert "http://" not in page.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in page and "<link" not in page and "src=" not in page


def test_the_json_names_the_service_and_the_bucket_bounds(server, monkeypatch):
    monkeypatch.setattr(metrics, "_service", "retriever")

    seen = json.loads(get(server, "/metrics.json")[1])

    assert seen["service"] == "retriever" and seen["bucket_bounds"] == list(resilience.BUCKETS)
    assert isinstance(seen["uptime_seconds"], int) and seen["uptime_seconds"] >= 0


def test_a_query_string_is_ignored_and_other_pages_are_not_found(server):
    assert get(server, "/metrics?name=x")[0] == 200
    assert get(server, "/metrics/extra")[0] == 404
    assert get(server, "/admin")[0] == 404


def test_only_get_is_allowed(server):
    status, _, headers = get(server, "/metrics", data=b"x=1")

    assert status == 405 and headers["Allow"] == "GET"


def test_a_token_is_required_when_one_is_set():
    protected = metrics.serve("127.0.0.1", 0, token="s3cret")

    try:
        assert get(protected, "/metrics")[0] == 401
        assert get(protected, "/metrics", token="wrong")[0] == 401
        assert get(protected, "/metrics", token="")[0] == 401
        assert get(protected, "/metrics.json")[0] == 401
        assert get(protected, "/metrics", token="s3cret")[0] == 200
        assert get(protected, "/nothing", token="s3cret")[0] == 404
        assert get(protected, "/")[0] == 200  # the page holds no numbers; it sends the token itself
    finally:
        protected.shutdown()
        protected.server_close()


# ---------- Starting it ----------

def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))

        return probe.getsockname()[1]


def test_it_starts_on_this_machine_only_by_default(monkeypatch):
    monkeypatch.delenv("METRICS_HOST", raising=False)
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    monkeypatch.setenv("METRICS_PORT", str(free_port()))

    running = metrics.start(9101)

    try:
        assert running is not None and running.server_address[0] == "127.0.0.1"
        assert get(running, "/metrics")[0] == 200
    finally:
        running.shutdown()
        running.server_close()


def test_the_default_port_is_used_when_the_environment_names_none(monkeypatch):
    monkeypatch.delenv("METRICS_PORT", raising=False)
    monkeypatch.delenv("METRICS_HOST", raising=False)
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    port = free_port()

    running = metrics.start(port)

    try:
        assert running is not None and running.server_address[1] == port
    finally:
        running.shutdown()
        running.server_close()


@pytest.mark.parametrize("port", ["0", "-1", "abc"])
def test_a_port_of_zero_or_not_a_number_turns_it_off(monkeypatch, port):
    monkeypatch.setenv("METRICS_PORT", port)

    assert metrics.start(9101) is None


def test_another_machine_needs_a_token_or_it_stays_off(monkeypatch):
    monkeypatch.setenv("METRICS_PORT", str(free_port()))
    monkeypatch.setenv("METRICS_HOST", "0.0.0.0")
    monkeypatch.delenv("METRICS_TOKEN", raising=False)

    assert metrics.start(9101) is None


def test_a_port_in_use_turns_it_off_without_stopping_the_service(monkeypatch):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        monkeypatch.setenv("METRICS_PORT", str(taken.getsockname()[1]))
        monkeypatch.delenv("METRICS_HOST", raising=False)
        monkeypatch.delenv("METRICS_TOKEN", raising=False)

        assert metrics.start(9101) is None


# ---------- the page links its services and colours records ----------

def test_the_footer_lists_every_service_and_leaves_out_the_page_itself():
    page = metrics.DASHBOARD.read_text(encoding="utf-8")

    for name, port in (("retriever", 9101), ("ingestion worker", 9102), ("records", 9103), ("llm", 9104), ("orchestrator", 9105)):
        assert f'["{name}", {port}]' in page

    assert "String(port) !== location.port" in page   # the service you are looking at is not linked to itself


def test_records_and_records_served_keep_one_colour_and_the_others_keep_theirs():
    page = metrics.DASHBOARD.read_text(encoding="utf-8")

    order = page.split("const ORDER = [", 1)[1].split("]", 1)[0]
    names = [part.strip().strip('"') for part in order.split(",")]

    # the first seven did not move; records takes the eighth and last colour
    assert names == ["groq", "gemini", "cohere", "exa", "tavily", "wikipedia", "duckduckgo", "records"]
    assert len(names) <= 8   # the page has eight colours; a ninth would be grey
    assert '.replace(/ \\(served\\)$/, "")' in page   # "records (served)" is the same colour as "records"


def test_the_llm_service_reuses_the_colours_of_series_that_never_share_its_page():
    page = metrics.DASHBOARD.read_text(encoding="utf-8")

    # the retriever's page shows "llm" and no longer "groq"; the LLM service's page shows "groq" and "llm (served)"
    # but never "records": so the palette still has eight colours and nothing shares one on a page
    assert 'const ALIAS = { "llm": "groq", "llm (served)": "records" };' in page
    assert "ALIAS[name] ||" in page
