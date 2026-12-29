"""Live updates between orchestrators through Redis Pub/Sub."""

import asyncio
import json

import fakeredis
import pytest
import redis

import live
import redis_store
import tickets
import websocket


@pytest.fixture
def server(monkeypatch):
    server = fakeredis.FakeServer()
    monkeypatch.setenv("REDIS_URL", "redis://:a-password@127.0.0.1:6379/0")
    monkeypatch.setattr(redis_store, "_connect", lambda url: fakeredis.FakeRedis(server=server))
    monkeypatch.setattr(live, "_connect", lambda url: fakeredis.FakeAsyncRedis(server=server))
    redis_store.forget_client()
    yield server
    redis_store.forget_client()


@pytest.fixture
def told(monkeypatch):
    box = []
    monkeypatch.setattr(websocket, "tell_user", lambda user_id, payload: box.append((user_id, payload["type"])))
    monkeypatch.setattr(websocket, "stop_answers", lambda user_id: box.append((user_id, "stopped")))
    return box


async def until(ready):
    for _ in range(200):
        if ready():
            return
        await asyncio.sleep(0.02)
    pytest.fail("nothing came")


def other(server, **message):
    """What another orchestrator sends."""

    return fakeredis.FakeRedis(server=server).publish(live.CHANNEL, json.dumps({"from": "another", **message}))


def with_listener(work):
    async def go():
        live.start()
        try:
            await work()
        finally:
            await live.stop()

    asyncio.run(go())


def test_a_change_in_another_process_reaches_the_pages_here(server, told):
    async def work():
        await until(lambda: other(server, user="alice", kind="reminders_changed"))
        await until(lambda: told)
        assert told == [("alice", "reminders_changed")]

    with_listener(work)


def test_a_change_made_here_is_told_once_here_and_sent_on_without_any_text(server, told):
    async def work():
        listener = fakeredis.FakeRedis(server=server).pubsub(ignore_subscribe_messages=True)
        listener.subscribe(live.CHANNEL)
        listener.get_message()
        await until(lambda: other(server, user="x", kind="unknown") == 2)

        live.tell("alice", "tracker_changed")
        assert told == [("alice", "tracker_changed")]  # at once

        seen = []

        def sent():
            message = listener.get_message()
            if message and b"alice" in message["data"]:
                seen.append(json.loads(message["data"]))
            return seen

        await until(sent)
        await asyncio.sleep(0.1)
        assert seen == [{"from": tickets.INSTANCE, "user": "alice", "kind": "tracker_changed"}]
        assert told == [("alice", "tracker_changed")]  # its own message does not come back

    with_listener(work)


def test_a_deleted_account_ends_its_work_in_every_process(server, told):
    mine = tickets.issue("alice")

    async def work():
        await until(lambda: other(server, user="alice", kind="stop"))
        await until(lambda: told)
        assert told == [("alice", "stopped")] and tickets.lookup(mine) is None

    with_listener(work)


@pytest.mark.parametrize("data", [b"x", b"[]", b"1", b'{"from": "a"}', b'{"from": "a", "user": 1, "kind": "stop"}',
                                  b'{"from": "a", "user": "alice", "kind": ["stop"]}', b'{"from": "a", "user": "alice", "kind": "other"}'])
def test_a_message_that_is_not_one_of_ours_is_ignored(told, data):
    live._heard(data)
    assert told == []


def test_without_redis_the_pages_here_still_hear_of_it(told, monkeypatch):
    monkeypatch.setenv("REDIS_URL", "")

    async def work():
        assert live._task is None
        live.tell("alice", "reminders_changed")

    with_listener(work)
    assert told == [("alice", "reminders_changed")]


def test_the_listener_comes_back_and_its_log_holds_no_address(server, told, monkeypatch, caplog):
    good, tries = live._connect, []

    def connect(address):
        tries.append(address)
        if len(tries) == 1:
            raise redis.ConnectionError(f"cannot reach {address}")
        return good(address)

    monkeypatch.setattr(live, "_connect", connect)

    async def work():
        await until(lambda: other(server, user="alice", kind="reminders_changed"))
        await until(lambda: told)

    with_listener(work)
    assert len(tries) == 2 and "ConnectionError" in caplog.text and "a-password" not in caplog.text
