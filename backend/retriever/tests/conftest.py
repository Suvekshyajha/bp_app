"""Test setup for the chat service.

The environment is prepared BEFORE any service module is imported: a
throw-away encryption key and a throw-away SQLite file, so tests never touch
the real chat.db.
"""

import asyncio
import os
import sys
import tempfile
import warnings

from cryptography.fernet import Fernet

os.environ["CHAT_ENCRYPTION_KEYS"] = Fernet.generate_key().decode()
# Never a real database: the tests empty their tables
os.environ["DATABASE_URL"] = ""
os.environ["SEARCH_HASH_KEY"] = ""  # the developer's own key must not reach the tests
os.environ["CHAT_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test_chat.db")
os.environ.setdefault("QDRANT_URL", "http://localhost:6333")
os.environ.setdefault("GROQ_API_KEY", "test-key")
# Fact extraction calls the embedding API: off unless a test turns it on
os.environ["RECORDS_EXTRA_KINDS_ENABLED"] = "true"  # the records child inherits it; a test turns it off with a fake
os.environ["FACTS_ENABLED"] = "false"
os.environ["CHAT_TITLES_ENABLED"] = "false"  # another model call: off unless a test turns it on
# The cross-encoder downloads a model: off unless a test turns it on
os.environ["RERANK_ENABLED"] = "false"
os.environ["HELP_CACHE_URL"] = ""  # the developer's own Redis must not reach the tests
os.environ["UNDERSTAND_ENABLED"] = "false"  # another model call: off unless a test turns it on
os.environ["GROQ_FALLBACK_API_KEY"] = ""  # never a real second client
os.environ["CARE_GROQ_API_KEY"] = ""  # the care step uses the faked main client


# On Windows, gRPC hands out the events of every loop in the process from one thread. An event for a loop that
# has already closed ends that thread, and every later gRPC call waits forever. Tests open and close a loop
# each, so this made the suite hang now and then. With the selector loop (what Linux uses) gRPC reads its
# events on the loops themselves and survives it. A service has one loop for its gRPC, so it is not affected.
if sys.platform == "win32":
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


# ---------------------------------------------------------------------------
# The records service. The journal and the trackers live there, and this
# service only reaches them through records_client, so the tests talk to a real
# one: a separate process with its own database and keys (the two services use
# the same module names, so they cannot share one Python process). It starts
# once per run; every test starts with its tables emptied.
# ---------------------------------------------------------------------------

import pytest
import socket
import sqlite3
import subprocess
import sys
import time

RECORDS_TOKEN = "records-test-token-0123456789"
RECORDS_TABLES = ("journal_entries", "tracker_records", "tracker_lists", "unit_rates", "study_cards", "reminders", "recurring")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))

        return probe.getsockname()[1]


_RIG: list = []


@pytest.fixture(scope="session")
def records_service():
    """A running records service. Yields the path of its database file."""

    import pathlib

    folder = tempfile.mkdtemp()
    database = os.path.join(folder, "records.db")
    port = _free_port()
    environment = {
        **os.environ,
        "RECORDS_ENCRYPTION_KEYS": Fernet.generate_key().decode(),
        "RECORDS_DATABASE_URL": "",
        "RECORDS_DB_PATH": database,
        "RECORDS_SERVICE_PORT": str(port),
        "RECORDS_SERVICE_TOKEN": RECORDS_TOKEN,
        "METRICS_PORT": "0",
        "PYTHONPATH": "",
    }
    environment.pop("CHAT_SERVICE_TOKEN", None)
    service = subprocess.Popen(
        [sys.executable, "main.py"], cwd=pathlib.Path(__file__).parent.parent.parent / "records",
        env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                break
            except OSError:
                if service.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("The records service did not start for the tests.")
                time.sleep(0.1)

        # This service has no path to records: calls go down a relay, here played by a forwarder
        from relay_rig import RelayRig

        rig = RelayRig(f"127.0.0.1:{port}", RECORDS_TOKEN).start()
        _RIG.append(rig)

        yield database
    finally:
        for rig in _RIG:
            rig.stop()
        service.terminate()
        try:
            service.wait(timeout=10)
        except subprocess.TimeoutExpired:
            service.kill()


@pytest.fixture(autouse=True)
def records(records_service):
    """Every test starts with nothing in the records service."""

    import relay_hub

    _RIG[0].point_at()  # a test that pointed it elsewhere gets the real one back

    # Every test runs as if a signed-in user's request were open (the orchestrator would have issued this)
    original = relay_hub._ticket
    relay_hub._ticket = lambda: "test-ticket"

    with sqlite3.connect(records_service, timeout=10) as connection:
        for table in RECORDS_TABLES:
            try:
                connection.execute(f"DELETE FROM {table}")
            except sqlite3.OperationalError:
                pass  # the service makes its tables when it starts

    yield

    relay_hub._ticket = original


@pytest.fixture
def relay_rig(records_service):
    """The forwarder between the retriever and the records service, to point at another address."""

    return _RIG[0]


# ---------------------------------------------------------------------------
# Shared fixtures for test_turn.py and test_grpc.py.
#
# They replace the model, the search and Qdrant with fakes by patching the
# names inside `turn` (the module that uses them). `turn` is imported inside
# the fixtures, not here, so test_chat_service.py can still install its own
# fakes before the service modules are first imported.
# ---------------------------------------------------------------------------

import asyncio

import pytest


async def drain_background():
    """Wait until the background indexing tasks started by a turn are done."""

    import turn

    while turn.jobs._background:
        await asyncio.gather(*list(turn.jobs._background), return_exceptions=True)
        # gather of finished tasks does not yield: let them leave the set
        await asyncio.sleep(0)


@pytest.fixture
def session_factory():
    """An empty database for this test. Yields SessionLocal."""

    from database import Base, SessionLocal, engine, migrate_schema

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    migrate_schema()

    yield SessionLocal


@pytest.fixture
def db(session_factory):
    """A session for looking at what was saved."""

    with session_factory() as session:
        yield session


class FakeModel:
    """Stands in for llm.stream_response.

    tokens       what it writes, one piece at a time
    fail_after   raise RuntimeError before writing token number N
    block_after  wait forever before writing token number N (until cancelled)
    calls        one dict per call: query, context, history, documents,
                 available_documents
    closed       True once the stream has been closed or has finished
    """

    def __init__(self):
        self.tokens = ["Hel", "lo"]
        self.fail_after = None
        self.block_after = None
        self.calls = []
        self.closed = False

    async def stream(self, query, context, history=None, documents=None, available_documents=None, **extra):
        self.calls.append({
            **extra,
            "query": query,
            "context": context,
            "history": history,
            "documents": documents,
            "available_documents": available_documents,
        })
        self.closed = False

        try:
            for number, token in enumerate(self.tokens):
                if self.block_after == number:
                    await asyncio.Event().wait()

                if self.fail_after == number:
                    raise RuntimeError("model failed")

                yield token
        finally:
            self.closed = True


@pytest.fixture
def model(monkeypatch):
    import turn

    fake = FakeModel()
    monkeypatch.setattr(turn.answer, "stream_response", fake.stream)
    return fake


@pytest.fixture
def indexed(monkeypatch):
    """Everything sent to Qdrant: (user_id, conversation_id, role, content)."""

    import turn

    stored = []

    def store_message(user_id, conversation_id, role, content, message_id=None):
        stored.append((user_id, conversation_id, role, content))
        return message_id

    monkeypatch.setattr(turn.memory, "store_message", store_message)
    return stored


class FakeSearch:
    """Stands in for retrieval.retrieve_messages.

    results  what the search returns
    error    if set, the search raises it
    calls    the keyword arguments of every search
    """

    def __init__(self):
        self.results = []
        self.error = None
        self.calls = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)

        if self.error:
            raise self.error

        return list(self.results)


@pytest.fixture
def retrieved(monkeypatch):
    import turn

    fake = FakeSearch()
    monkeypatch.setattr(turn.memory, "retrieve_messages", fake)
    return fake

@pytest.fixture(autouse=True)
def one_model_client(monkeypatch):
    """Every model call in a test goes through the main client, which each test fakes. The care and reader
    clients are separate objects in production (the LLM service picks their keys); here they are off."""

    import llm

    monkeypatch.setattr(llm, "care_client", None)
    monkeypatch.setattr(llm, "reader_client", None)
    monkeypatch.setattr(llm, "study_client", None)


@pytest.fixture(autouse=True)
def no_real_models(monkeypatch):
    """No test may load a real embedding model (slow, may use the network)."""
    import common.embeddings as emb

    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(1)
        raise RuntimeError("tried to load a real embedding model")

    monkeypatch.setattr(emb, "get_dense", refuse)
    monkeypatch.setattr(emb, "get_sparse", refuse)
    yield
    assert not attempts, "this test (or a background task it started) tried to load a real embedding model"


# ---------------------------------------------------------------------------
# Document search fakes (step 5). `turn` talks to doc_retrieval and to
# embed_query; both are replaced here, so no test needs Qdrant or a model.
# ---------------------------------------------------------------------------

DOC_VECTORS = {"dense": [1.0, 0.0], "sparse": {"indices": [1], "values": [1.0]}}


@pytest.fixture(autouse=True)
def no_real_document_store(monkeypatch):
    """A turn looks up the user's documents when none is chosen, and no test
    may reach a real Qdrant for that. By default "no document was ever
    ingested": doc_retrieval answers from that without a network call. Tests
    that need documents use the doc_search fixture below (or install their own
    fake client, like test_doc_retrieval.py)."""

    import doc_retrieval

    monkeypatch.setattr(doc_retrieval, "_collection_exists", lambda: False)


class FakeDocSearch:
    """Stands in for doc_retrieval and embed_query.

    states        document id -> "ready" / "processing" / "missing"
                  (an id that is not listed is "ready")
    results       the excerpts the search returns
    error         if set, the excerpt search raises it
    library       the user's documents: [{"document_id", "filename"}]
    library_error if set, listing the documents raises it
    calls         the keyword arguments of every excerpt search
    state_calls   (user_id, document_ids) of every status check
    library_calls the user id of every document listing
    embeds        the text of every question that was embedded
    """

    def __init__(self):
        self.states = {}
        self.results = []
        self.error = None
        self.library = []
        self.library_error = None
        self.calls = []
        self.state_calls = []
        self.library_calls = []
        self.embeds = []

    def embed_query(self, text):
        self.embeds.append(text)
        return DOC_VECTORS

    def document_states(self, user_id, document_ids):
        self.state_calls.append((user_id, list(document_ids)))
        return {d: self.states.get(d, "ready") for d in document_ids}

    def list_documents(self, user_id):
        self.library_calls.append(user_id)

        if self.library_error:
            raise self.library_error

        return list(self.library)

    def document_names(self, user_id, document_ids):
        names = {d["document_id"]: d["filename"] for d in self.library}
        return {d: names[d] for d in document_ids if d in names}

    def retrieve_document_chunks(self, **kwargs):
        self.calls.append(kwargs)

        if self.error:
            raise self.error

        return list(self.results)


@pytest.fixture
def doc_search(monkeypatch):
    import turn

    fake = FakeDocSearch()
    monkeypatch.setattr(turn.search, "embed_query", fake.embed_query)
    monkeypatch.setattr(turn.search.doc_retrieval, "document_states", fake.document_states)
    monkeypatch.setattr(turn.search.doc_retrieval, "list_documents", fake.list_documents)
    monkeypatch.setattr(turn.search.doc_retrieval, "document_names", fake.document_names)
    monkeypatch.setattr(turn.search.doc_retrieval, "retrieve_document_chunks", fake.retrieve_document_chunks)
    return fake


# ---------------------------------------------------------------------------
# The question rewriter (rewrite_question node). No test may call the real
# model, so its client is always replaced.
# ---------------------------------------------------------------------------

class FakeRewriter:
    """Stands in for llm.async_client.

    reply  what the model answers (empty = the original question is used)
    error  if set, the call raises it
    hang   the call never returns
    calls  the keyword arguments of every call
    """

    def __init__(self):
        self.reply = ""
        self.error = None
        self.hang = False
        self.calls = []
        self.chat = self.completions = self  # client.chat.completions.create

    async def create(self, **kwargs):
        from types import SimpleNamespace

        self.calls.append(kwargs)

        if self.hang:
            await asyncio.Event().wait()

        if self.error:
            raise self.error

        message = SimpleNamespace(content=self.reply)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture(autouse=True)
def rewriter(monkeypatch):
    import llm

    fake = FakeRewriter()
    monkeypatch.setattr(llm, "async_client", fake, raising=False)
    return fake


@pytest.fixture(autouse=True)
def search_hits_without_rows(request, monkeypatch):
    """Most tests hand the search fake hits that have no row in SQL. For them
    only forgotten messages are filtered; test_security_fixes.py checks the
    real rule (a hit must also still exist)."""

    if request.module.__name__.endswith("test_security_fixes"):
        return

    import repository

    monkeypatch.setattr(
        repository, "usable_ids",
        lambda ids: set(ids) - repository.forgotten_ids(ids),
    )


@pytest.fixture(autouse=True)
def fresh_resilience():
    """No test sees another test's call counts, open breaker or cached query vectors."""

    from common import resilience

    resilience.reset()
    yield
    resilience.reset()


@pytest.fixture(autouse=True)
def fresh_study_memory():
    """No test sees the guide parts or the questions another test made."""

    import study_gen
    import study_guide

    study_gen._asked_before.clear()
    study_guide._kept.clear()
