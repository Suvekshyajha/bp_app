"""Talking to the app like a browser: which passages count, and what is always cleaned up."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

import app_client

PASSAGE = {"id": "p", "score": 0.8, "payload": {"document_id": "d1", "filename": "leave-2025-12345678.md", "content": "25 days"}}


class Socket:
    def __init__(self, replies):
        self.replies, self.sent = list(replies), []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def send(self, text):
        self.sent.append(json.loads(text))

    async def recv(self):
        return json.dumps(self.replies.pop(0))


@pytest.fixture
def app(monkeypatch):
    """A client whose socket gives `app.replies`, and which notes every other request."""

    calls = []

    def answer(request):
        calls.append((request.method, request.url.path, request.headers.get("cookie"), request.headers.get("origin")))
        if request.url.path == "/api/login":
            return httpx.Response(200, json={}, headers={"set-cookie": "session_id=abc; Secure; HttpOnly; Path=/"})
        return httpx.Response(204)

    client = app_client.AppClient("http://127.0.0.1:8000", "http://localhost:5173", transport=httpx.MockTransport(answer))
    client.calls, client.replies, client.sockets = calls, [], []

    def connect(_address, **options):
        client.sockets.append((Socket(client.replies), options))
        return client.sockets[-1][0]

    async def no_wait(_seconds):
        client.waited = _seconds

    monkeypatch.setattr(app_client, "connect", connect)
    monkeypatch.setattr(app_client.asyncio, "sleep", no_wait)
    return client


def ask(app):
    async def go():
        await app.login("tester@example.com", "pw")
        return await app.ask("How many days?", ["d1"])

    return asyncio.run(go())


def test_only_document_chunks_become_contexts(app):
    app.replies = [{"type": "token", "content": "25"}, {"type": "done", "answer": "25 days [C1]", "results": [PASSAGE, {"id": "m", "score": 0.7, "payload": {"role": "user", "content": "an old message"}}]}]
    found = ask(app)

    assert found.text == "25 days [C1]"
    assert found.contexts == [{"document": "leave-2025-12345678.md", "text": "25 days"}]
    sent = app.sockets[0][0].sent[0]
    assert sent["document_ids"] == ["d1"] and sent["query"] == "How many days?"


def test_a_secure_cookie_still_reaches_the_app_on_this_machine(app):
    """The app sets a Secure cookie, which a plain http client would keep back."""

    app.replies = [{"type": "done", "answer": "x", "results": []}]
    ask(app)

    assert app.sockets[0][1]["proxy"] is None  # a proxy would read the cookie
    assert app.sockets[0][1]["additional_headers"]["Cookie"] == "session_id=abc"
    assert app.calls[-1][2:] == ("session_id=abc", "http://localhost:5173")


def test_the_chat_is_deleted_after_an_error(app):
    app.replies = [{"error": "Something went wrong."}]

    with pytest.raises(app_client.AppError, match="went wrong"):
        ask(app)

    chat = app.sockets[0][0].sent[0]["conversation_id"]
    assert app.calls[-1][:2] == ("DELETE", f"/api/conversations/{chat}")


def test_a_rate_limit_is_waited_out_once(app):
    app.replies = [{"error": "Too quickly.", "retry_after": 7}, {"type": "done", "answer": "x", "results": []}]

    assert ask(app).text == "x" and app.waited == 8


def test_the_daily_limit_is_not_waited_out(app):
    app.replies = [{"error": "You have reached today's message limit.", "retry_after": 40_000}]

    with pytest.raises(app_client.AppError, match="today's"):
        ask(app)


@pytest.mark.parametrize("url, allowed", [
    ("http://127.0.0.1:8000", True), ("http://localhost:8000", True), ("https://infomate.example", False), ("http://127.0.0.1.evil.example", False),
])
def test_another_host_is_refused_without_remote(url, allowed):
    assert app_client.is_this_machine(url) is allowed


# Someone's own documents: only our own name with a hash may ever be deleted
MINE = [{"id": f"mine{n}", "filename": name, "status": "ready"} for n, name in enumerate(("leave-2025-notes.md", "leave-2025-appendix.md", "leave-2025-draft1.docx"))]


def test_missing_documents_are_uploaded_and_an_older_version_is_deleted(tmp_path, monkeypatch):
    path = tmp_path / "leave-2025.md"
    path.write_text("new text", encoding="utf-8")
    stored = [{"id": "old", "filename": "leave-2025-00000000.md", "status": "ready"}, *MINE]

    def answer(request):
        if request.method == "GET":
            return httpx.Response(200, json=stored)
        if request.method == "DELETE":
            stored[:] = [one for one in stored if not request.url.path.endswith(one["id"])]
            return httpx.Response(204)
        name = request.content.split(b'filename="')[1].split(b'"')[0].decode()
        stored.append({"id": "new", "filename": name, "status": "ready"})
        return httpx.Response(202, json={})

    client = app_client.AppClient("http://127.0.0.1:8000", "http://localhost:5173", transport=httpx.MockTransport(answer))

    assert asyncio.run(client.ensure_documents([path])) == {"leave-2025": "new"}
    assert asyncio.run(client.ensure_documents([path])) == {"leave-2025": "new"}  # nothing is uploaded twice
    assert [one["id"] for one in stored] == ["mine0", "mine1", "mine2", "new"]


@pytest.mark.parametrize("reply", [httpx.Response(503), httpx.ConnectError("down")])
def test_a_chat_that_cannot_be_deleted_is_said_and_keeps_the_answer(app, reply, capsys):
    app.replies = [{"type": "done", "answer": "x", "results": []}]
    normal = app.transport.handler

    def answer(request):
        if request.method != "DELETE":
            return normal(request)
        if isinstance(reply, Exception):
            raise reply
        return reply

    app.transport = httpx.MockTransport(answer)

    assert ask(app).text == "x"
    assert "could not be deleted" in capsys.readouterr().out


def test_a_busy_model_is_asked_again_in_a_new_chat_after_a_minute(app, monkeypatch):
    waited = []

    async def sleep(seconds):
        waited.append(seconds)

    monkeypatch.setattr(app_client.asyncio, "sleep", sleep)
    chats = []

    async def one(chat, question, document_ids):
        chats.append(chat)
        if len(chats) < 3:
            raise app_client.Busy(app_client.BUSY)
        return app_client.Answer("3 years", [])

    monkeypatch.setattr(app, "_ask", one)
    assert asyncio.run(app.ask("How long?", [])).text == "3 years"
    assert len(set(chats)) == 3 and waited == [app_client.BUSY_WAIT] * 2


def test_a_model_that_stays_busy_ends_the_run(app, monkeypatch):
    async def sleep(_seconds):
        pass

    async def busy(*_):
        raise app_client.Busy(app_client.BUSY)

    monkeypatch.setattr(app_client.asyncio, "sleep", sleep)
    monkeypatch.setattr(app, "_ask", busy)
    with pytest.raises(app_client.AppError, match="limit of the day"):
        asyncio.run(app.ask("How long?", []))


def test_the_busy_reply_is_the_one_the_app_sends():
    source = (Path(app_client.__file__).parent.parent / "orchestrator" / "websocket.py").read_text(encoding="utf-8")
    assert app_client.BUSY in source
