"""The language-model service: the only process that holds model keys and talks to Groq.

It stores nothing, logs no text and knows no user. The retriever (and any service after it) reaches
it only through llm.proto, with the service token on every call.
"""

import asyncio
import logging
import os
from pathlib import Path

import grpc
from dotenv import load_dotenv

# The settings (and the Groq keys that clients.py reads when it is imported) come from the .env file next to
# this one, whatever folder the service is started from. A variable already set in the real environment wins.
# This must run before the project modules below are imported.
load_dotenv(Path(__file__).resolve().with_name(".env"))

import llm_pb2_grpc  # noqa: E402
from common import grpc_server, metrics  # noqa: E402
from common.log import setup_logging  # noqa: E402
from common.service_auth import require_service_token  # noqa: E402
from servicer import LlmServicer  # noqa: E402

logger = logging.getLogger(__name__)

PORT = int(os.getenv("LLM_SERVICE_PORT", "50053"))
BIND_HOST = os.getenv("LLM_BIND_HOST", "127.0.0.1")
TLS_CERT = os.getenv("LLM_TLS_CERT")
TLS_KEY = os.getenv("LLM_TLS_KEY")
TLS_CLIENT_CA = os.getenv("LLM_TLS_CLIENT_CA")
SERVICE_TOKEN = os.getenv("LLM_SERVICE_TOKEN") or None
ALLOW_NO_AUTH = os.getenv("LLM_ALLOW_NO_AUTH", "").lower() == "true"
# A prompt is at most about 24,000 characters; leave room for history and for a long list
MAX_MESSAGE_BYTES = 1024 * 1024


def build_server(token: str | None) -> grpc.aio.Server:
    server = grpc.aio.server(
        interceptors=grpc_server.server_interceptors(token, count_as="llm (served)"),
        options=[("grpc.max_receive_message_length", MAX_MESSAGE_BYTES)],
    )
    llm_pb2_grpc.add_LlmServiceServicer_to_server(LlmServicer(), server)

    return server


async def serve() -> None:
    # Refuse to start without a service token, before anything else
    token = require_service_token(SERVICE_TOKEN, ALLOW_NO_AUTH, BIND_HOST, name="LLM_SERVICE_TOKEN")

    server = build_server(token)
    grpc_server.add_port(server, BIND_HOST, PORT, TLS_CERT, TLS_KEY, TLS_CLIENT_CA, "LLM")
    await server.start()

    metrics.start(int(os.getenv("METRICS_PORT", "9104")), "llm")

    print(f"LLM service running on {BIND_HOST}:{PORT}")

    try:
        await server.wait_for_termination()
    except asyncio.CancelledError:
        await server.stop(grace=5)
        raise


if __name__ == "__main__":
    setup_logging("llm")
    asyncio.run(serve())
