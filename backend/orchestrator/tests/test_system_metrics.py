"""The numbers of all services in one answer: what is asked, and what a missing service looks like
(who may see it is tested in test_admin.py)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import system_metrics
from common import metrics


@pytest.fixture
def nothing_running(monkeypatch):
    for service in system_metrics.SERVICES:
        monkeypatch.setenv(f"{service.upper()}_METRICS_URL", "http://127.0.0.1:1")


@pytest.fixture
def served():
    """A real metrics server of this process, as every service has one."""

    running = []

    def start(token=""):
        running.append(metrics.serve("127.0.0.1", 0, token))
        return f"http://127.0.0.1:{running[-1].server_address[1]}"

    yield start

    for server in running:
        server.shutdown()


def by_id(found):
    return {one["id"]: one for one in found}


@pytest.mark.asyncio
async def test_every_service_is_listed_and_one_that_is_down_does_not_hide_the_others(monkeypatch, nothing_running, served):
    monkeypatch.setenv("RETRIEVER_METRICS_URL", served())

    found = by_id(await system_metrics.collect())

    assert list(found) == ["orchestrator", "retriever", "llm", "records", "ingestion"]
    assert found["orchestrator"]["status"] == found["retriever"]["status"] == "up"
    assert "providers" in found["retriever"]["metrics"]
    assert found["llm"] == {"id": "llm", "status": "down", "metrics": None}


@pytest.mark.asyncio
async def test_the_token_is_sent_and_a_wrong_one_is_told_apart_from_a_service_that_is_down(monkeypatch, nothing_running, served):
    monkeypatch.setenv("LLM_METRICS_URL", served("secret"))

    assert by_id(await system_metrics.collect())["llm"]["status"] == "refused"

    monkeypatch.setenv("METRICS_TOKEN", "secret")

    assert by_id(await system_metrics.collect())["llm"]["status"] == "up"


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [b"<html>", json.dumps([1]).encode(), json.dumps({"providers": 3}).encode()])
async def test_another_program_on_the_port_counts_as_down(monkeypatch, nothing_running, body):
    class Other(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("RECORDS_METRICS_URL", f"http://127.0.0.1:{server.server_address[1]}")

    try:
        assert by_id(await system_metrics.collect())["records"]["status"] == "down"
    finally:
        server.shutdown()
        server.server_close()
