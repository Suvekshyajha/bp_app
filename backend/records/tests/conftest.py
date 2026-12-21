"""Test setup for the records service.

The environment is prepared BEFORE any service module is imported: its own
throw-away encryption keys and a throw-away SQLite file, so tests never touch
a real database.
"""

import os
import tempfile

from cryptography.fernet import Fernet

os.environ["ENCRYPTION_KEYS_VAR"] = "RECORDS_ENCRYPTION_KEYS"
os.environ["RECORDS_ENCRYPTION_KEYS"] = Fernet.generate_key().decode()
os.environ["RECORDS_DATABASE_URL"] = ""
os.environ["RECORDS_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test_records.db")
os.environ.pop("APP_ENV", None)

import grpc  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402

import records_pb2_grpc  # noqa: E402
from database import Base, engine, prepare_schema  # noqa: E402
from main import build_server  # noqa: E402

TOKEN = "records-test-token-0123456789"


@pytest.fixture(autouse=True)
def empty_tables():
    prepare_schema()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    yield


@pytest_asyncio.fixture
async def stub():
    """A client for a real server on a local port, with the token on."""

    server = build_server(TOKEN)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    yield records_pb2_grpc.RecordsServiceStub(channel), TOKEN
    await channel.close()
    await server.stop(None)


class Caller:
    """Calls with the token, so a test says only what it is about."""

    def __init__(self, stub, token):
        self.stub, self.token = stub, token

    def __getattr__(self, name):
        method = getattr(self.stub, name)

        async def call(request, token=None):
            return await method(request, metadata=(("authorization", f"Bearer {token or self.token}"),))

        return call


@pytest_asyncio.fixture
async def records(stub):
    return Caller(*stub)
