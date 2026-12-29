"""Uses the running app the way a browser does: logs in, uploads the test documents, asks, and deletes the chat."""

import asyncio
import hashlib
import json
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from websockets.asyncio.client import connect

ANSWER_SECONDS = 180
READY_SECONDS = 180
BUSY = "The assistant is busy right now. Please try again in a moment."  # its words for a limit of the model
BUSY_WAIT = 65  # a limit of a minute is over then
BUSY_TRIES = 6
MAX_WAIT = 120  # a longer limit is the day's, and not worth waiting for


class AppError(Exception):
    """The app did not do what was asked. The text can be shown."""


class Busy(AppError):
    """A limit of the app's own model: of a minute, or of the day."""


@dataclass
class Answer:
    text: str
    contexts: list[dict]  # [{"document", "text"}], in the order the search gave them


def is_this_machine(url: str) -> bool:
    return urlsplit(url).hostname in ("127.0.0.1", "localhost", "::1")


def passages(results: list[dict]) -> list[dict]:
    """The document passages among what the search found; old chat messages and web pages have no document id."""

    found = [one["payload"] for one in results]

    return [{"document": one["filename"], "text": one["content"]} for one in found if one.get("document_id")]


class AppClient:
    def __init__(self, base_url: str, origin: str, transport: httpx.AsyncBaseTransport | None = None):
        self.base = base_url.rstrip("/")
        self.origin = origin
        self.cookie = ""
        self.transport = transport

    async def _send(self, method: str, path: str, **options) -> httpx.Response:
        # The cookie goes by hand: the app marks it Secure, so a client keeps it back on http://127.0.0.1
        headers = {"Origin": self.origin, **({"Cookie": self.cookie} if self.cookie else {})}

        try:
            async with httpx.AsyncClient(base_url=self.base, timeout=60, trust_env=False, transport=self.transport) as client:
                return await client.request(method, path, headers=headers, **options)
        except httpx.HTTPError as error:
            raise AppError(f"The app does not answer at {self.base} ({type(error).__name__}). Is it running?") from None

    async def login(self, email: str, password: str) -> None:
        reply = await self._send("POST", "/api/login", json={"email": email, "password": password})

        if reply.status_code != 200:
            raise AppError(f"Login refused (HTTP {reply.status_code}). Check EVAL_EMAIL and EVAL_PASSWORD, and that EVAL_ORIGIN is allowed.")

        self.cookie = reply.headers["set-cookie"].split(";")[0]

    async def _documents(self) -> dict[str, dict]:
        reply = await self._send("GET", "/api/documents")

        if reply.status_code != 200:
            raise AppError(f"The document list could not be read (HTTP {reply.status_code}).")

        return {one["filename"]: one for one in reply.json()}

    async def ensure_documents(self, files: list[Path]) -> dict[str, str]:
        """The id in the library of each of these files, by its name without the ending, uploaded first if they are missing or have changed. The name
        carries a part of the content's hash, so an older version is found and deleted."""

        wanted = {f"{path.stem}-{hashlib.sha256(path.read_bytes()).hexdigest()[:8]}.md": path for path in files}
        stored = await self._documents()

        for name, one in stored.items():
            if name not in wanted and any(re.fullmatch(re.escape(path.stem) + r"-[0-9a-f]{8}\.md", name) for path in files):
                await self._send("DELETE", f"/api/documents/{one['id']}")

        for name, path in wanted.items():
            if stored.get(name, {}).get("status") in (None, "failed"):
                await self._upload(name, path.read_bytes())

        end = time.monotonic() + READY_SECONDS

        while True:
            stored = await self._documents()
            states = {name: stored.get(name, {}).get("status") for name in wanted}

            if all(state == "ready" for state in states.values()):
                return {path.stem: stored[name]["id"] for name, path in wanted.items()}

            if "failed" in states.values() or time.monotonic() > end:
                raise AppError(f"Not every test document became ready: {states}")

            await asyncio.sleep(3)

    async def _upload(self, name: str, content: bytes) -> None:
        for _ in range(2):
            reply = await self._send("POST", "/api/documents", files={"file": (name, content, "text/markdown")})

            if reply.status_code != 429:
                break

            await asyncio.sleep(int(reply.headers.get("retry-after", "60")) + 1)

        if reply.status_code >= 400:
            raise AppError(f"{name} could not be uploaded (HTTP {reply.status_code}).")

    async def ask(self, question: str, document_ids: list[str]) -> Answer:
        """One question in a new chat, which is deleted afterwards, so no answer can lean on an earlier one."""

        for tries_left in reversed(range(BUSY_TRIES)):
            chat = str(uuid.uuid4())

            try:
                return await asyncio.wait_for(self._ask(chat, question, document_ids), ANSWER_SECONDS + MAX_WAIT)
            except TimeoutError:
                raise AppError("The app took too long to answer.") from None
            except Busy:
                if not tries_left:
                    raise AppError("The app's model stayed busy: its limit of the day is probably used up.") from None
            finally:
                await self._forget(chat)

            print(f"    the model is busy: asking again in {BUSY_WAIT} seconds", flush=True)
            await asyncio.sleep(BUSY_WAIT)

        raise AssertionError("not reached")

    async def _forget(self, chat: str) -> None:
        """Never an error: the answer is there, and a chat left behind harms no later question."""

        try:
            deleted = (await self._send("DELETE", f"/api/conversations/{chat}")).status_code in (204, 404)
        except AppError:
            deleted = False

        if not deleted:
            print("    The test chat could not be deleted: delete it in the test account.")

    async def _ask(self, chat: str, question: str, document_ids: list[str]) -> Answer:
        message = json.dumps({"conversation_id": chat, "user_message_id": str(uuid.uuid4()), "query": question, "document_ids": document_ids})
        address = "ws" + self.base.removeprefix("http") + "/ws/chat"

        try:
            async with connect(address, origin=self.origin, additional_headers={"Cookie": self.cookie}, max_size=None, proxy=None) as socket:
                await socket.send(message)
                waited = False

                while True:
                    event = json.loads(await socket.recv())

                    if event.get("type") == "done":
                        return Answer(event["answer"], passages(event["results"]))

                    if "error" in event:
                        if event["error"] == BUSY:
                            raise Busy(BUSY)

                        wait = event.get("retry_after")

                        if waited or not wait or wait > MAX_WAIT:
                            raise AppError(event["error"])

                        waited = True
                        await asyncio.sleep(wait + 1)
                        await socket.send(message)
        except AppError:
            raise
        except TimeoutError:
            raise
        except Exception as error:  # refused or closed by the app
            raise AppError(f"The chat connection ended ({type(error).__name__}).") from None
