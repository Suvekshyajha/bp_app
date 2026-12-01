"""The Qdrant client every service uses, built in one place.

The API key is sent with every request, and so are chat and document data.
Over plain http:// on a real network both travel unencrypted, so in
production (APP_ENV=production) QDRANT_URL must be https://. Plain http:// is
fine to this machine or to a Docker service name (a private network), for
example the local Qdrant from docker-compose.yml; there the client's
"insecure connection" warning is only noise and is silenced.
"""

import ipaddress
import logging
import os
import warnings
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

__all__ = ["make_qdrant_client", "check_qdrant_url"]

_LOCAL_NAMES = {"localhost"}


def _clean(raw: str) -> str:
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1].strip()
    return value


def _is_local(host: str) -> bool:
    """This machine, or a single-label name such as a Docker service
    ("qdrant"), which only resolves inside a private network."""

    if host in _LOCAL_NAMES or ("." not in host and ":" not in host):
        return True

    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_qdrant_url(url: str, api_key: str | None, production: bool) -> str:
    """"secure" (https), "local" (http on this machine or a private network)
    or "insecure" (http elsewhere, development only). Raises ValueError for a
    bad address, and for remote http in production. Messages never hold the
    key."""

    parts = urlsplit(url)

    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("QDRANT_URL must be an http:// or https:// address")

    if parts.scheme == "https":
        return "secure"

    if _is_local(parts.hostname):
        return "local"

    if production:
        raise ValueError(
            "QDRANT_URL must use https:// in production: with http:// the API "
            "key and all data would travel unencrypted"
        )

    return "insecure"


def make_qdrant_client(timeout: float):
    """A QdrantClient for QDRANT_URL and QDRANT_API_KEY (load .env first)."""

    url = _clean(os.getenv("QDRANT_URL", ""))
    api_key = _clean(os.getenv("QDRANT_API_KEY", "")) or None

    if not url:
        raise ValueError("QDRANT_URL is not configured")

    production = os.getenv("APP_ENV", "").strip().lower() == "production"
    kind = check_qdrant_url(url, api_key, production)

    if kind == "insecure":
        logger.warning(
            "QDRANT_URL uses http:// to another machine: data%s travel without "
            "encryption. Use https:// (required with APP_ENV=production).",
            " and the API key" if api_key else "",
        )

    from qdrant_client import QdrantClient

    with warnings.catch_warnings():
        # Locally the key never leaves this machine or private network; for
        # "insecure" our own warning above already says it
        warnings.filterwarnings("ignore", message="Api key is used with an insecure connection")

        return QdrantClient(url=url, api_key=api_key, timeout=timeout)
