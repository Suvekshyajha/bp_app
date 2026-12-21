"""The records service starts its own metrics page (port 9103 unless METRICS_PORT says otherwise).

It runs as a separate program, the way it does for real, on free ports and with its own throw-away
database and keys.
"""

import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

import grpc
import pytest
from cryptography.fernet import Fernet

import records_pb2
import records_pb2_grpc

SERVICE = pathlib.Path(__file__).resolve().parent.parent
TOKEN = "metrics-page-token-0123456789"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))

        return probe.getsockname()[1]


def get(port: int, path: str):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as reply:
        return reply.status, reply.read().decode(), reply.headers


def wait_for(port: int, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 30

    while True:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            return
        except OSError:
            if process.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("The records service did not start for the test.")
            time.sleep(0.1)


@pytest.fixture
def running():
    """Start the service with the metrics page on a free port. Yields (grpc port, metrics port)."""

    started = []

    def start(metrics_port: int):
        grpc_port = free_port()
        environment = {
            **os.environ,
            "RECORDS_ENCRYPTION_KEYS": Fernet.generate_key().decode(),
            "RECORDS_DATABASE_URL": "",
            "RECORDS_DB_PATH": os.path.join(tempfile.mkdtemp(), "metrics.db"),
            "RECORDS_SERVICE_PORT": str(grpc_port),
            "RECORDS_SERVICE_TOKEN": TOKEN,
            "METRICS_PORT": str(metrics_port),
            "PYTHONPATH": "",
        }
        for name in ("METRICS_HOST", "METRICS_TOKEN"):
            environment.pop(name, None)

        process = subprocess.Popen(
            [sys.executable, "main.py"], cwd=SERVICE, env=environment,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        started.append(process)
        wait_for(grpc_port, process)

        return grpc_port

    yield start

    for process in started:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def test_the_page_and_the_numbers_are_served_and_name_the_service(running):
    metrics_port = free_port()
    running(metrics_port)

    status, page, _ = get(metrics_port, "/")
    assert status == 200 and "<html" in page.lower()

    status, body, _ = get(metrics_port, "/metrics.json")
    assert status == 200 and json.loads(body)["service"] == "records"

    status, text, headers = get(metrics_port, "/metrics")
    assert status == 200 and headers.get_content_type() == "text/plain"


def test_a_call_to_the_service_shows_up_as_records_served(running):
    metrics_port = free_port()
    grpc_port = running(metrics_port)

    with grpc.insecure_channel(f"127.0.0.1:{grpc_port}") as channel:
        records_pb2_grpc.RecordsServiceStub(channel).SaveRecord(
            records_pb2.SaveRecordRequest(
                user_id="user-xyz-secret", id="r1", amount="450", unit="Rs", category="lunch-secret",
                entry_date="2026-12-05",
            ),
            metadata=(("authorization", f"Bearer {TOKEN}"),),
        )

    shown = get(metrics_port, "/metrics.json")[1]
    served = json.loads(shown)["providers"]["records (served)"]

    assert served["ops"]["SaveRecord"]["calls"] == 1
    assert served["ops"]["SaveRecord"]["outcomes"] == {"ok": 1}
    assert served["limit"] == 0 and served["breaker"]["state"] == "closed"

    # what the user wrote is on neither the json nor the Prometheus text
    for secret in ("user-xyz-secret", "lunch-secret"):
        assert secret not in shown and secret not in get(metrics_port, "/metrics")[1]


def test_the_service_runs_normally_with_the_metrics_page_turned_off(running):
    grpc_port = running(0)  # METRICS_PORT=0: off

    with grpc.insecure_channel(f"127.0.0.1:{grpc_port}") as channel:
        reply = records_pb2_grpc.RecordsServiceStub(channel).Health(
            records_pb2.HealthRequest(), metadata=(("authorization", f"Bearer {TOKEN}"),),
        )

    assert reply.ok
