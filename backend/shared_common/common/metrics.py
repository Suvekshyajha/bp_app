"""The numbers of this process, shown over HTTP: a dashboard at `/`, `/metrics` (Prometheus text) and
`/metrics.json`.

What it shows (counts and seconds only, never any text of a user): per outside service and operation
the calls by outcome, the duration histogram, calls in flight, the concurrency limit and the state of the
circuit breaker (`common.resilience`); the caches; and the model tokens (`common.usage`).

Every service is its own process, so each one serves its own numbers on its own port:
`METRICS_PORT` (the retriever 9101, the ingestion worker 9102; `0` turns it off). It listens on
`METRICS_HOST` (default 127.0.0.1: this machine only). Any other host needs `METRICS_TOKEN`, sent as
`Authorization: Bearer <token>`; with a token set, it is required on every host.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import resilience, usage

logger = logging.getLogger(__name__)

PREFIX = "infomate"
LOOPBACK = ("127.0.0.1", "localhost", "::1")
DASHBOARD = Path(__file__).with_name("dashboard.html")

_started = time.time()
_service = ""  # which process this is, set by start()


def _label(value) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def _labels(**pairs) -> str:
    return "{" + ",".join(f'{key}="{_label(value)}"' for key, value in pairs.items()) + "}"


def _number(value: float) -> str:
    return f"{value:.6g}" if isinstance(value, float) else str(value)


def snapshot() -> dict:
    """Everything as plain data (the JSON view)."""

    seen = resilience.snapshot()
    seen["service"] = _service
    seen["uptime_seconds"] = round(time.time() - _started)
    seen["bucket_bounds"] = list(resilience.BUCKETS)
    seen["tokens"] = [
        {"step": step, "model": model, **counts} for (step, model), counts in sorted(usage.totals().items())
    ]

    return seen


def render() -> str:
    """Everything as Prometheus text."""

    seen = snapshot()
    out: list[str] = []

    def head(name: str, kind: str, text: str) -> None:
        out.append(f"# HELP {PREFIX}_{name} {text}")
        out.append(f"# TYPE {PREFIX}_{name} {kind}")

    providers = seen["providers"]

    head("provider_calls_total", "counter", "Calls to an outside service, by outcome.")
    for name, one in providers.items():
        for op, stats in one["ops"].items():
            for outcome, count in sorted(stats["outcomes"].items()):
                out.append(f"{PREFIX}_provider_calls_total{_labels(provider=name, op=op, outcome=outcome)} {count}")

    head("provider_call_seconds", "histogram", "How long calls to an outside service took.")
    for name, one in providers.items():
        for op, stats in one["ops"].items():
            running = 0

            for bound, count in zip(resilience.BUCKETS, stats["buckets"]):
                running += count
                out.append(f"{PREFIX}_provider_call_seconds_bucket{_labels(provider=name, op=op, le=_number(bound))} {running}")

            out.append(f'{PREFIX}_provider_call_seconds_bucket{_labels(provider=name, op=op, le="+Inf")} {stats["calls"]}')
            out.append(f"{PREFIX}_provider_call_seconds_sum{_labels(provider=name, op=op)} {_number(stats['total_seconds'])}")
            out.append(f"{PREFIX}_provider_call_seconds_count{_labels(provider=name, op=op)} {stats['calls']}")

    head("provider_in_flight", "gauge", "Calls running now.")
    for name, one in providers.items():
        out.append(f"{PREFIX}_provider_in_flight{_labels(provider=name)} {one['in_flight']}")

    head("provider_concurrency_limit", "gauge", "Most calls allowed at once (0 = no limit).")
    for name, one in providers.items():
        out.append(f"{PREFIX}_provider_concurrency_limit{_labels(provider=name)} {one['limit']}")

    head("provider_breaker_state", "gauge", "Circuit breaker: 0 closed, 1 open, 2 half open (testing).")
    for name, one in providers.items():
        state = {"closed": 0, "open": 1, "half_open": 2}[one["breaker"]["state"]]
        out.append(f"{PREFIX}_provider_breaker_state{_labels(provider=name)} {state}")

    head("cache_hits_total", "counter", "Answers served from a cache.")
    for name, one in seen["caches"].items():
        out.append(f"{PREFIX}_cache_hits_total{_labels(cache=name)} {one['hits']}")

    head("cache_misses_total", "counter", "Lookups a cache could not answer.")
    for name, one in seen["caches"].items():
        out.append(f"{PREFIX}_cache_misses_total{_labels(cache=name)} {one['misses']}")

    head("model_tokens_total", "counter", "Model tokens, by step, model and kind.")
    for row in seen["tokens"]:
        for kind in ("prompt", "completion"):
            out.append(f"{PREFIX}_model_tokens_total{_labels(step=row['step'], model=row['model'], kind=kind)} {row[kind]}")

    head("model_calls_total", "counter", "Model calls that reported their tokens, by step and model.")
    for row in seen["tokens"]:
        out.append(f"{PREFIX}_model_calls_total{_labels(step=row['step'], model=row['model'])} {row['calls']}")

    return "\n".join(out) + "\n"


class _Handler(BaseHTTPRequestHandler):
    token: str = ""

    def _send(self, status: int, body: str, kind: str = "text/plain; charset=utf-8", *, extra: dict | None = None) -> None:
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")

        for key, value in (extra or {}).items():
            self.send_header(key, value)

        self.end_headers()
        self.wfile.write(data)

    def _allowed(self) -> bool:
        if not self.token:
            return True

        given = self.headers.get("Authorization", "")
        wanted = f"Bearer {self.token}"

        return hmac.compare_digest(given.encode(), wanted.encode())

    def do_GET(self) -> None:  # noqa: N802 (the name http.server looks for)
        path = self.path.split("?", 1)[0]

        # The page holds no numbers: it asks /metrics.json for them, with the token when one is set
        if path in ("/", "/dashboard"):
            return self._send(200, DASHBOARD.read_text(encoding="utf-8"), "text/html; charset=utf-8", extra={
                "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'",
                "X-Content-Type-Options": "nosniff",
            })

        if path not in ("/metrics", "/metrics.json"):
            return self._send(404, "not found\n")

        if not self._allowed():
            return self._send(401, "unauthorized\n", extra={"WWW-Authenticate": "Bearer"})

        if path == "/metrics":
            return self._send(200, render(), "text/plain; version=0.0.4; charset=utf-8")

        self._send(200, json.dumps(snapshot(), indent=2), "application/json")

    def _refuse(self) -> None:
        self._send(405, "method not allowed\n", extra={"Allow": "GET"})

    do_POST = do_PUT = do_DELETE = do_PATCH = _refuse

    def log_message(self, *args) -> None:  # one log line per scrape would drown the others
        return


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows "reuse" would let a second process share a port that is already taken
    allow_reuse_address = os.name != "nt"


def serve(host: str, port: int, token: str = "") -> ThreadingHTTPServer:
    """Start the metrics server in a background thread. `port` 0 picks a free one (see `server_address`)."""

    handler = type("Handler", (_Handler,), {"token": token})
    server = _Server((host, port), handler)
    threading.Thread(target=server.serve_forever, name="metrics", daemon=True).start()

    return server


def start(default_port: int, name: str = "") -> ThreadingHTTPServer | None:
    """Start it from the environment (see the top of this file). None when it is off or not allowed.
    `name` says which service this is, on the page."""

    global _service

    _service = name

    try:
        port = int(os.getenv("METRICS_PORT", "").strip() or default_port)
    except ValueError:
        logger.warning("METRICS_PORT is not a number; the metrics page is off")
        return None

    host = os.getenv("METRICS_HOST", "").strip() or "127.0.0.1"
    token = os.getenv("METRICS_TOKEN", "").strip()

    if port <= 0:
        return None

    if host not in LOOPBACK and not token:
        logger.warning("Metrics are off: METRICS_HOST is not this machine, so METRICS_TOKEN is needed")
        return None

    try:
        server = serve(host, port, token)
    except OSError as error:
        logger.warning("Metrics are off: port %d is not free (%s)", port, type(error).__name__)
        return None

    logger.info("Dashboard on http://%s:%d/ (numbers at /metrics)%s", host, server.server_address[1], " (token needed)" if token else "")

    return server
