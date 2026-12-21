"""When Groq says a limit has run out, a backup key or model answers instead."""

import asyncio
from types import SimpleNamespace

import pytest

import groq_backup


class Limit(Exception):
    status_code = 429

    def __init__(self, retry_after=None):
        super().__init__("limit")
        headers = {} if retry_after is None else {"retry-after": retry_after}
        self.response = SimpleNamespace(headers=headers)


class Broken(Exception):
    status_code = 401


class Client:
    """Records the calls. `fail` maps a model to what is raised for it."""

    def __init__(self, name, log, fail=None):
        self.name, self.log, self.fail = name, log, fail or {}
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, **arguments):
        self.log.append((self.name, arguments["model"]))
        self.arguments = arguments

        if arguments["model"] in self.fail:
            raise self.fail[arguments["model"]]

        return f"{self.name}:{arguments['model']}"


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(groq_backup, "_now", lambda: now[0])
    return now


def ask(client, model="big", **extra):
    return asyncio.run(client.chat.completions.create(model=model, **extra))


def test_without_a_limit_only_the_main_key_is_used(clock):
    log = []
    both = groq_backup.WithBackup(Client("main", log), Client("spare", log), ["small"])

    assert ask(both) == "main:big"
    assert log == [("main", "big")]


def test_the_order_is_backup_key_then_backup_model(clock):
    log = []
    main = Client("main", log, {"big": Limit()})
    spare = Client("spare", log, {"big": Limit()})

    assert ask(groq_backup.WithBackup(main, spare, ["small"])) == "main:small"
    assert log == [("main", "big"), ("spare", "big"), ("main", "small")]


def test_a_backup_model_works_without_a_second_key(clock):
    log = []
    only = groq_backup.WithBackup(Client("main", log, {"big": Limit()}), None, ["small"])

    assert ask(only) == "main:small"


def test_a_limited_key_is_left_alone_until_groq_allows_it(clock):
    log = []
    main = Client("main", log, {"big": Limit("30")})
    both = groq_backup.WithBackup(main, Client("spare", log), [])

    ask(both)
    log.clear()
    ask(both)
    assert log == [("spare", "big")]

    clock[0] += 31
    main.fail = {}
    assert ask(both) == "main:big"


def test_when_everything_is_limited_the_limit_error_is_raised(clock):
    log = []
    first = Limit("30")
    both = groq_backup.WithBackup(Client("main", log, {"big": first}), Client("spare", log, {"big": Limit("30")}), [])

    with pytest.raises(Limit):
        ask(both)

    log.clear()

    with pytest.raises(Limit):
        ask(both)

    assert log == [("main", "big")]  # all resting: one try, so the caller gets a real answer


def test_other_errors_do_not_switch(clock):
    log = []
    both = groq_backup.WithBackup(Client("main", log, {"big": Broken()}), Client("spare", log), ["small"])

    with pytest.raises(Broken):
        ask(both)

    assert log == [("main", "big")]


def test_a_broken_backup_is_passed_over(clock):
    log = []
    both = groq_backup.WithBackup(
        Client("main", log, {"big": Limit()}), Client("spare", log, {"big": Broken(), "small": Broken()}), ["small"]
    )

    assert ask(both) == "main:small"


def test_a_setting_only_gpt_oss_knows_is_not_sent_to_another_model(clock):
    log = []
    main = Client("main", log, {"openai/gpt-oss-120b": Limit()})
    only = groq_backup.WithBackup(main, None, ["other-model"])

    ask(only, model="openai/gpt-oss-120b", reasoning_effort="low")

    assert "reasoning_effort" not in main.arguments


def test_nothing_set_leaves_the_client_as_it_is(monkeypatch):
    monkeypatch.delenv("GROQ_FALLBACK_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_FALLBACK_MODELS", raising=False)
    client = object()

    assert groq_backup.wrap(client, make=lambda key: pytest.fail("no key was set")) is client


def test_the_settings_are_read(monkeypatch):
    monkeypatch.setenv("GROQ_FALLBACK_API_KEY", " second ")
    monkeypatch.setenv("GROQ_FALLBACK_MODELS", "a, b,")
    main = SimpleNamespace(with_options=lambda **options: ("main", options))

    wrapped = groq_backup.wrap(main, make=lambda key: key)

    assert wrapped.backup == "second" and wrapped.models == ["a", "b"]
    assert wrapped.primary == ("main", {"max_retries": 0})  # switch at once, do not wait
