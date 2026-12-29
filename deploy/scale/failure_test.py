"""What users notice when a part stops: two orchestrators behind Nginx, with Postgres and Redis.

    backend/.venv/Scripts/python.exe deploy/scale/failure_test.py

It checks, one after the other: both copies answer; Tracker data is reached through either; a change on one is told to a
page on the other; a logout on one counts on the other at once; one copy is killed; Redis is stopped and comes back.
Each line says what was seen. It ends with an error if one of them is not as it should be.
"""

import json
import sys
import threading
import time
import uuid
from collections import Counter

import httpx
from websockets.sync.client import connect

from stack import REDIS, Stack, docker

ORIGIN = "http://localhost:5173"
failed = []


def check(what: str, good: bool, seen: str = "") -> None:
    print(f"{'ok  ' if good else 'FAIL'}  {what}{f'  ({seen})' if seen else ''}", flush=True)

    if not good:
        failed.append(what)


def headers(token: str) -> dict:
    return {"Cookie": f"session_id={token}", "Origin": ORIGIN}


def page(port: int, token: str):
    """An open chat page: its live connection."""

    return connect(f"ws://127.0.0.1:{port}/ws/chat", additional_headers={"Cookie": f"session_id={token}"}, origin=ORIGIN)


def next_message(socket, kind: str, seconds: float = 5) -> bool:
    end = time.time() + seconds

    while (left := end - time.time()) > 0:
        try:
            if json.loads(socket.recv(timeout=left)).get("type") == kind:
                return True
        except Exception:
            break

    return False


class Visitors:
    """People who keep using the app through Nginx while something happens. Every answer is counted."""

    def __init__(self, front: str, tokens: list[str]):
        self.front, self.tokens = front, tokens
        self.seen, self.servers, self.slowest, self.going = Counter(), Counter(), 0.0, True
        self.threads = [threading.Thread(target=self._use, args=(token,)) for token in tokens]

    def _use(self, token: str) -> None:
        with httpx.Client(timeout=30, headers=headers(token)) as client:
            while self.going:
                started = time.perf_counter()
                try:
                    reply = client.get(f"{self.front}/api/me")
                    self.seen[reply.status_code] += 1
                    self.servers[reply.headers.get("x-served-by", "?").split(",")[-1].strip()] += 1
                except httpx.HTTPError as error:
                    self.seen[type(error).__name__] += 1
                self.slowest = max(self.slowest, time.perf_counter() - started)
                time.sleep(0.02)

    def __enter__(self) -> "Visitors":
        for thread in self.threads:
            thread.start()

        return self

    def __exit__(self, *_) -> None:
        self.going = False
        for thread in self.threads:
            thread.join()

    def all_answered(self) -> bool:
        return set(self.seen) == {200}

    def __str__(self) -> str:
        return f"{dict(self.seen)}, slowest {self.slowest * 1000:.0f} ms"


def remind(port: int, token: str) -> None:
    """Save a reminder for next year: the page of that user is told that its list changed."""

    reply = httpx.put(f"http://127.0.0.1:{port}/api/reminders/{uuid.uuid4()}", headers=headers(token), timeout=15, json={
        "text": "test", "day": f"{time.gmtime().tm_year + 1}-01-15", "time": "09:00", "zone": "UTC", "repeat": "none", "email": False,
    })
    assert reply.status_code == 200, reply.text


def main() -> None:
    with Stack(copies=2, redis=True, users=30, nginx=True, chat_service=True, TRUST_CLOUDFLARE="true",
               API_IP_LIMIT="1000000") as stack:
        one, two = stack.ports
        front = f"http://127.0.0.1:{stack.front}"
        asha, bimal, *others = stack.tokens

        with Visitors(front, others[:8]) as visitors:
            time.sleep(3)
        check("both copies answer through one address", visitors.all_answered() and len(visitors.servers) == 2,
              f"{visitors}, shared {sorted(visitors.servers.values())}")

        names = {}
        for port in (one, two, one, two):  # in turn: neither may push the other's connection out
            reply = httpx.get(f"http://127.0.0.1:{port}/api/facts", headers=headers(asha), timeout=20)
            names.setdefault(port, []).append((reply.status_code, len(reply.json().get("items", []))))
        check("the chat service reads Tracker data through either copy",
              all(seen == [(200, 1), (200, 1)] for seen in names.values()), str(list(names.values())))

        with page(two, asha) as open_page:
            time.sleep(0.5)
            started = time.perf_counter()
            remind(one, asha)
            told = next_message(open_page, "reminders_changed")
            check("a change on copy 1 reaches a page on copy 2", told, f"{(time.perf_counter() - started) * 1000:.0f} ms")

        me = [f"http://127.0.0.1:{port}/api/me" for port in (one, two)]
        before = [httpx.get(url, headers=headers(bimal)).status_code for url in me * 2]
        httpx.post(f"http://127.0.0.1:{one}/api/logout", headers=headers(bimal))
        after = [httpx.get(url, headers=headers(bimal)).status_code for url in me]
        check("a logout on copy 1 counts on copy 2 at once", before == [200] * 4 and after == [401, 401], f"{before} then {after}")

        with Visitors(front, others[:8]) as visitors:
            time.sleep(1.5)
            stack.processes[0].kill()
            time.sleep(5)
        check("copy 1 is killed: nobody is logged out and no page load fails", visitors.all_answered(), str(visitors))

        with page(stack.front, asha) as again:
            again.send(json.dumps({"type": "ping"}))
            check("a page that lost its connection gets one on the other copy", next_message(again, "pong"))

        reply = httpx.get(f"http://127.0.0.1:{two}/api/facts", headers=headers(asha), timeout=20)
        check("Tracker data is still there", reply.status_code == 200 and len(reply.json()["items"]) == 1)

        with Visitors(front, others[8:16]) as visitors:
            time.sleep(1.5)
            docker("stop", "-t", "1", REDIS)
            time.sleep(5)
        check("Redis is stopped: every page still loads", visitors.all_answered(), str(visitors))

        leaving = others[20]
        first = httpx.get(me[1], headers=headers(leaving)).status_code
        httpx.post(f"http://127.0.0.1:{two}/api/logout", headers=headers(leaving))
        last = httpx.get(me[1], headers=headers(leaving)).status_code
        check("a logout works without Redis", (first, last) == (200, 401), f"{first} then {last}")

        reply = httpx.get(f"http://127.0.0.1:{two}/api/facts", headers=headers(asha), timeout=20)
        check("Tracker data does not need Redis", reply.status_code == 200 and len(reply.json()["items"]) == 1)

        # Both come back
        docker("start", REDIS)
        stack.processes[0] = stack.orchestrator(one)
        from stack import wait_for
        wait_for(one)

        told, end = False, time.time() + 45
        with page(one, asha) as open_page:
            while not told and time.time() < end:
                remind(two, asha)
                told = next_message(open_page, "reminders_changed", 2)
        check("both come back by themselves: live updates cross again", told)

        with Visitors(front, others[:8]) as visitors:
            time.sleep(3)
        check("both copies share the work again", visitors.all_answered() and len(visitors.servers) == 2, str(visitors))

        if failed:
            stack.show_logs()

    print(f"\n{len(failed)} failed" if failed else "\nAll as it should be")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
