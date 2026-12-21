"""The records service: journal entries, tracker lists, tracker records, unit rates and budgets.

It owns its own database and its own encryption keys, and it calls no outside
service. The chat service and the orchestrator reach it only through
records.proto, with the service token on every call.
"""

import asyncio
import logging
import os

# This service's keys are RECORDS_ENCRYPTION_KEYS, not the chat service's.
# Named before anything is encrypted (common.crypto reads it on first use).
os.environ.setdefault("ENCRYPTION_KEYS_VAR", "RECORDS_ENCRYPTION_KEYS")

import grpc  # noqa: E402

import records_pb2_grpc  # noqa: E402
from common import grpc_server, metrics  # noqa: E402
from common.crypto import check_configured  # noqa: E402
from common.log import setup_logging  # noqa: E402
from common.service_auth import require_service_token  # noqa: E402
from database import prepare_schema  # noqa: E402
from servicer import RecordsServicer  # noqa: E402

logger = logging.getLogger(__name__)

PORT = int(os.getenv("RECORDS_SERVICE_PORT", "50052"))
BIND_HOST = os.getenv("RECORDS_BIND_HOST", "127.0.0.1")
TLS_CERT = os.getenv("RECORDS_TLS_CERT")
TLS_KEY = os.getenv("RECORDS_TLS_KEY")
TLS_CLIENT_CA = os.getenv("RECORDS_TLS_CLIENT_CA")
SERVICE_TOKEN = os.getenv("RECORDS_SERVICE_TOKEN") or None
ALLOW_NO_AUTH = os.getenv("RECORDS_ALLOW_NO_AUTH", "").lower() == "true"
# The longest message accepted: a journal entry is at most 10,000 characters
MAX_MESSAGE_BYTES = 256 * 1024


def build_server(token: str | None) -> grpc.aio.Server:
    server = grpc.aio.server(
        interceptors=grpc_server.server_interceptors(token, count_as="records (served)"),
        options=[("grpc.max_receive_message_length", MAX_MESSAGE_BYTES)],
    )
    records_pb2_grpc.add_RecordsServiceServicer_to_server(RecordsServicer(), server)

    return server


async def serve() -> None:
    # Refuse to start without a service token, before anything else
    token = require_service_token(SERVICE_TOKEN, ALLOW_NO_AUTH, BIND_HOST, name="RECORDS_SERVICE_TOKEN")

    # Stop right away if the keys are missing, not on the first save
    check_configured()
    prepare_schema()

    server = build_server(token)
    grpc_server.add_port(server, BIND_HOST, PORT, TLS_CERT, TLS_KEY, TLS_CLIENT_CA, "RECORDS")
    await server.start()

    metrics.start(int(os.getenv("METRICS_PORT", "9103")), "records")

    print(f"Records service running on {BIND_HOST}:{PORT}")

    try:
        await server.wait_for_termination()
    except asyncio.CancelledError:
        await server.stop(grace=5)
        raise


if __name__ == "__main__":
    setup_logging("records")
    asyncio.run(serve())
