"""The LLM service starts its own metrics page (port 9104 unless METRICS_PORT says otherwise).

It runs as a separate program, the way it does for real, on free ports.
"""

import json
import os
import pathlib
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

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
                raise RuntimeError("The LLM service did not start for the test.")
            time.sleep(0.1)


@pytest.fixture
def running():
    started = []

    def start(metrics_port: int):
        grpc_port = free_port()
        environment = {
            **os.environ,
            "LLM_SERVICE_PORT": str(grpc_port),
            "LLM_SERVICE_TOKEN": TOKEN,
            "GROQ_API_KEY": "dummy",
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
    assert status == 200 and json.loads(body)["service"] == "llm"

    status, _, headers = get(metrics_port, "/metrics")
    assert status == 200 and headers.get_content_type() == "text/plain"


def test_the_service_runs_with_the_metrics_page_turned_off(running):
    grpc_port = running(0)

    socket.create_connection(("127.0.0.1", grpc_port), timeout=2).close()
