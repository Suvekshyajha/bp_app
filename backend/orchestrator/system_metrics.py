"""The numbers of every service in one answer, for the administrator's System page.

Each service serves its own numbers on this machine (common.metrics). This module asks all of them at once.
Only counts and times come back, never anything a user wrote. The addresses come from the environment
(`RETRIEVER_METRICS_URL` and so on, for a service that runs elsewhere or on another port), never from a request.
"""

import asyncio
import logging
import os

import httpx

from common import metrics

logger = logging.getLogger(__name__)

OWN = "orchestrator"
# id, and where its numbers are unless the environment says otherwise
SERVICES = {"retriever": 9101, "llm": 9104, "records": 9103, "ingestion": 9102}
TIMEOUT_SECONDS = 2.0


def _address(service: str) -> str:
    given = os.getenv(f"{service.upper()}_METRICS_URL", "").strip()

    return (given or f"http://127.0.0.1:{SERVICES[service]}").rstrip("/") + "/metrics.json"


async def _ask(client: httpx.AsyncClient, service: str) -> dict:
    """One service's numbers; `status` says why there are none."""

    nothing = {"id": service, "metrics": None}

    try:
        reply = await client.get(_address(service))
        found = reply.json() if reply.status_code == 200 else None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
        logger.info("No metrics from a service: service=%s reason=%s", service, type(error).__name__)
        return {**nothing, "status": "down"}

    if reply.status_code == 401:
        return {**nothing, "status": "refused"}  # METRICS_TOKEN is not the same in both .env files

    if not isinstance(found, dict) or not isinstance(found.get("providers"), dict):
        return {**nothing, "status": "down"}  # something else answers on that port

    return {"id": service, "status": "up", "metrics": found}


async def collect() -> list[dict]:
    token = os.getenv("METRICS_TOKEN", "").strip()
    headers = {"Authorization": f"Bearer {token}"} if token else {}

    # trust_env: a proxy set on the machine must not be asked for an address on the machine itself
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, headers=headers, trust_env=False) as client:
        others = await asyncio.gather(*(_ask(client, service) for service in SERVICES))

    return [{"id": OWN, "status": "up", "metrics": metrics.snapshot()}, *others]
