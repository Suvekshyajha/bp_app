"""The whole chain, three real processes: retriever side (this process) -> relay -> the orchestrator's
relay worker (a separate process running the orchestrator's own code) -> the records service (a child).

It proves what the design promises: the user is the TICKET's, never the one the retriever writes, and
a forged ticket reaches nothing.
"""

import asyncio
import pathlib
import subprocess
import sys
import threading
import uuid

import grpc
import pytest

import records_client
import records_pb2
import relay_hub
import relay_pb2_grpc

ORCHESTRATOR = pathlib.Path(__file__).resolve().parent.parent.parent / "orchestrator"

# Runs in the orchestrator's folder with its modules: issues two tickets, tells us, then serves the relay
MINI = """
import asyncio, sys
import relay_worker, tickets
real, other = tickets.issue("real-user"), tickets.issue("other-user")
print("READY", real, other, flush=True)
asyncio.run(relay_worker.run())
"""


class HubServer:
    """A fresh hub served on a free port, on its own loop thread."""

    def __init__(self):
        self.hub = relay_hub.RelayHub()
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._stop = None
        self.port = 0
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()
        assert self._ready.wait(15)

        return self

    def _run(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._main())

    async def _main(self):
        self._stop = asyncio.Event()
        server = grpc.aio.server()
        relay_pb2_grpc.add_RecordsRelayServicer_to_server(self.hub, server)
        self.port = server.add_insecure_port("127.0.0.1:0")
        await server.start()
        self._ready.set()
        await self._stop.wait()
        await server.stop(None)

    def stop(self):
        self._loop.call_soon_threadsafe(self._stop.set)
        self._thread.join(timeout=10)


@pytest.fixture
def chain(relay_rig, monkeypatch):
    hub = HubServer().start()
    monkeypatch.setattr(relay_hub, "hub", hub.hub)

    environment = {
        **__import__("os").environ,
        "CHAT_SERVICE_ADDRESS": f"127.0.0.1:{hub.port}",
        "CHAT_SERVICE_TOKEN": "",
        "RECORDS_SERVICE_ADDRESS": relay_rig.real,
        "RECORDS_SERVICE_TOKEN": relay_rig.token,
        "PYTHONPATH": "",
    }
    for name in ("CHAT_TLS_CA", "CHAT_TLS_CLIENT_CERT", "CHAT_TLS_CLIENT_KEY", "RECORDS_TLS_CA",
                 "RECORDS_TLS_CLIENT_CERT", "RECORDS_TLS_CLIENT_KEY", "RECORDS_RELAY_ENABLED"):
        environment.pop(name, None)

    process = subprocess.Popen(
        [sys.executable, "-c", MINI], cwd=ORCHESTRATOR, env=environment,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )

    try:
        line = process.stdout.readline().split()
        assert line and line[0] == "READY", "the orchestrator side did not start for the test"

        deadline = __import__("time").monotonic() + 15
        while not hub.hub.connected():
            assert __import__("time").monotonic() < deadline, "the orchestrator never opened the relay"
            __import__("time").sleep(0.05)

        yield {"real": line[1], "other": line[2]}
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()

        hub.stop()


def as_ticket(monkeypatch, ticket):
    monkeypatch.setattr(relay_hub, "_ticket", lambda: ticket)


def save(user_id, category, amount="450"):
    return records_client.call("SaveRecord", records_pb2.SaveRecordRequest(
        user_id=user_id, id=str(uuid.uuid4()), amount=amount, unit="Rs", category=category, entry_date="2026-12-05"))


def listed(user_id):
    return [r.category for r in records_client.call("ListRecords", records_pb2.ListRecordsRequest(user_id=user_id, limit=100)).items]


def test_a_record_saved_with_a_ticket_is_read_back_with_it(chain, monkeypatch):
    as_ticket(monkeypatch, chain["real"])

    assert save("real-user", "lunch").saved
    assert listed("real-user") == ["lunch"]


def test_the_user_the_retriever_writes_is_replaced_by_the_tickets(chain, monkeypatch):
    as_ticket(monkeypatch, chain["real"])
    assert save("attacker", "lunch").saved  # written under "attacker", saved under the ticket's user

    # asking for someone else's records with the same ticket still shows only the ticket's own
    assert listed("someone-else") == ["lunch"]

    # the other user's ticket sees none of it, whatever name the request carries
    as_ticket(monkeypatch, chain["other"])
    assert listed("real-user") == [] and listed("attacker") == []


def test_a_forged_or_empty_ticket_reaches_nothing(chain, monkeypatch):
    real = chain["real"]
    one_letter_off = real[:-1] + ("A" if real[-1] != "A" else "E")  # never the real ticket itself

    for ticket in ("forged-ticket-value", "x" * 43, one_letter_off):
        as_ticket(monkeypatch, ticket)

        with pytest.raises(records_client.RecordsUnavailable):
            save("real-user", "stolen")

    as_ticket(monkeypatch, None)
    with pytest.raises(records_client.RecordsUnavailable):
        listed("real-user")

    as_ticket(monkeypatch, chain["real"])
    assert listed("real-user") == []  # nothing got in


def test_when_the_orchestrator_side_stops_records_become_unavailable(chain, monkeypatch):
    as_ticket(monkeypatch, chain["real"])
    assert save("real-user", "lunch").saved

    next(iter(relay_hub.hub._connections.values())).fail()  # the stream is gone, as when the orchestrator dies

    with pytest.raises(records_client.RecordsUnavailable):
        listed("real-user")
