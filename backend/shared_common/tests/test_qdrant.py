"""make_qdrant_client: the API key never travels unencrypted over a real
network, and the harmless warning for a local Qdrant is silenced."""

import logging
import sys
import types
import warnings

import pytest

from common.qdrant import check_qdrant_url, make_qdrant_client

KEY = "QDRANT-SECRET-KEY"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("APP_ENV", "QDRANT_URL", "QDRANT_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def fake_client(monkeypatch):
    """Stands in for qdrant_client.QdrantClient (not installed with
    shared_common alone). Warns like the real one for http + key."""

    made = []

    class QdrantClient:
        def __init__(self, url, api_key, timeout):
            made.append({"url": url, "api_key": api_key, "timeout": timeout})
            if api_key is not None and url.startswith("http://"):
                warnings.warn("Api key is used with an insecure connection.", UserWarning)

    module = types.ModuleType("qdrant_client")
    module.QdrantClient = QdrantClient
    monkeypatch.setitem(sys.modules, "qdrant_client", module)
    return made


# ---------- the rule ----------

@pytest.mark.parametrize("url", [
    "http://localhost:6333", "http://127.0.0.1:6333", "http://[::1]:6333",
    "http://qdrant:6333",  # a Docker service name: a private network
])
@pytest.mark.parametrize("production", [True, False])
def test_local_http_is_allowed_everywhere(url, production):
    assert check_qdrant_url(url, KEY, production) == "local"


@pytest.mark.parametrize("production", [True, False])
def test_https_is_allowed_everywhere(production):
    assert check_qdrant_url("https://abc.cloud.qdrant.io:6333", KEY, production) == "secure"


@pytest.mark.parametrize("key", [KEY, None])
def test_remote_http_refuses_to_start_in_production(key):
    with pytest.raises(ValueError, match="QDRANT_URL must use https:// in production") as caught:
        check_qdrant_url("http://abc.cloud.qdrant.io:6333", key, production=True)

    assert KEY not in str(caught.value)


def test_remote_http_only_warns_in_development():
    assert check_qdrant_url("http://abc.cloud.qdrant.io:6333", KEY, production=False) == "insecure"


@pytest.mark.parametrize("url", ["", "localhost:6333", "ftp://qdrant:6333", "http://"])
def test_a_bad_url_is_refused_without_the_key(url):
    with pytest.raises(ValueError) as caught:
        check_qdrant_url(url, KEY, production=False)

    assert "QDRANT_URL" in str(caught.value)
    assert KEY not in str(caught.value)


# ---------- the client ----------

def test_a_local_qdrant_gets_no_warning(fake_client, monkeypatch, recwarn):
    monkeypatch.setenv("QDRANT_URL", "http://localhost:6333")
    monkeypatch.setenv("QDRANT_API_KEY", KEY)

    make_qdrant_client(timeout=30)

    assert fake_client == [{"url": "http://localhost:6333", "api_key": KEY, "timeout": 30}]
    assert not [w for w in recwarn if "insecure" in str(w.message)]


def test_a_remote_http_qdrant_logs_our_own_warning(fake_client, monkeypatch, caplog):
    monkeypatch.setenv("QDRANT_URL", "http://abc.cloud.qdrant.io:6333")
    monkeypatch.setenv("QDRANT_API_KEY", KEY)

    with caplog.at_level(logging.WARNING, logger="common.qdrant"):
        with warnings.catch_warnings(record=True):
            make_qdrant_client(timeout=30)

    assert "without encryption" in caplog.text
    assert KEY not in caplog.text


def test_production_with_remote_http_makes_no_client(fake_client, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("QDRANT_URL", "http://abc.cloud.qdrant.io:6333")
    monkeypatch.setenv("QDRANT_API_KEY", KEY)

    with pytest.raises(ValueError):
        make_qdrant_client(timeout=30)

    assert fake_client == []


def test_quotes_spaces_and_an_empty_key_are_cleaned(fake_client, monkeypatch):
    monkeypatch.setenv("QDRANT_URL", ' "https://abc.cloud.qdrant.io:6333" ')
    monkeypatch.setenv("QDRANT_API_KEY", "  ")

    make_qdrant_client(timeout=60)

    assert fake_client == [{"url": "https://abc.cloud.qdrant.io:6333", "api_key": None, "timeout": 60}]


def test_a_missing_url_is_refused(fake_client):
    with pytest.raises(ValueError, match="QDRANT_URL is not configured"):
        make_qdrant_client(timeout=30)
