"""The orchestrator has a metrics page (port 9105 unless METRICS_PORT says otherwise) that shows its calls to records."""

import json
import socket
import urllib.request

import pytest

import main
import records_client
from common import resilience


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))

        return probe.getsockname()[1]


def _get(port: int, path: str) -> str:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as reply:
        return reply.read().decode()


@pytest.mark.asyncio
async def test_the_page_names_the_service_and_counts_records_calls_without_any_text(monkeypatch):
    port = _free_port()
    monkeypatch.setenv("METRICS_PORT", str(port))
    resilience.reset()

    async with main.lifespan(main.app):
        # a call the relay worker would make: records is not running here, so it counts as unreachable
        monkeypatch.setattr(records_client, "ADDRESS", "127.0.0.1:1")
        await records_client.close()
        code, reply, why = await records_client.call("Health", b"", "secret-user-id")
        assert why == "unreachable"

        shown = json.loads(_get(port, "/metrics.json"))
        assert shown["service"] == "orchestrator"
        assert shown["providers"]["records"]["ops"]["Health"]["outcomes"] == {"connection": 1}
        assert "secret-user-id" not in json.dumps(shown) and "secret-user-id" not in _get(port, "/metrics")
