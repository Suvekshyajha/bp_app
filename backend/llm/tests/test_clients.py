"""The keys: what each role uses, and that every client is guarded."""

import pytest

import clients
import groq_backup
import groq_guard


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for name in ("GROQ_API_KEY", "CARE_GROQ_API_KEY", "GROQ_FALLBACK_API_KEY", "GROQ_FALLBACK_MODELS", "STUDY_GROQ_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    clients.reset()
    yield
    clients.reset()


def test_no_main_key_is_refused_with_a_clear_message():
    with pytest.raises(ValueError, match="GROQ_API_KEY is not configured"):
        clients.build()


def test_with_only_the_main_key_every_role_uses_it(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k1")

    assert clients.for_key("main") is clients.for_key("care") is clients.for_key("reader") is clients.for_key("study")
    assert isinstance(clients.for_key("main"), groq_guard.Guarded)


def test_care_and_reader_get_their_own_guarded_clients_when_their_keys_are_set(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k1")
    monkeypatch.setenv("CARE_GROQ_API_KEY", "k2")
    monkeypatch.setenv("GROQ_FALLBACK_API_KEY", "k3")

    main, care, reader = (clients.for_key(name) for name in ("main", "care", "reader"))

    assert len({id(main), id(care), id(reader)}) == 3
    assert all(isinstance(client, groq_guard.Guarded) for client in (main, care, reader))


def test_the_study_page_uses_its_own_key_and_never_the_others(monkeypatch):
    for name, key in (("GROQ_API_KEY", "k1"), ("GROQ_FALLBACK_API_KEY", "k3"), ("GROQ_FALLBACK_MODELS", "m2"), ("STUDY_GROQ_API_KEY", " k4 ")):
        monkeypatch.setenv(name, key)

    built = []
    real = clients.AsyncGroq
    monkeypatch.setattr(clients, "AsyncGroq", lambda **options: built.append(options["api_key"]) or real(**options))
    monkeypatch.setattr(groq_guard, "wrap", lambda client: client)
    found = clients.build()

    assert built.count("k4") == 1 and found.study.api_key == "k4"
    assert not isinstance(found.study, groq_backup.WithBackup) and found.study is not found.main


def test_the_clients_are_built_once(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k1")

    assert clients.get() is clients.get()


def test_an_unknown_role_falls_back_to_the_main_client(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k1")

    assert clients.for_key("nope") is clients.for_key("main")
