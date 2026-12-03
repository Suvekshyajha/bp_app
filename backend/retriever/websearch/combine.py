"""Turning what the services returned into a short list of safe sources."""

import hashlib
import ipaddress
import itertools
import logging
import os
from urllib.parse import urlsplit

from common.sanitize import clean_for_prompt, find_injection, strip_hidden_characters

logger = logging.getLogger("websearch")

MAX_RESULTS = int(os.getenv("WEB_MAX_RESULTS", "5"))
MAX_PER_SITE = 2
MAX_CONTENT_CHARS = 1200
MAX_TITLE_CHARS = 150
MAX_URL_CHARS = 500
# Only this much of a page is looked at, so a hostile one cannot keep us busy
MAX_CHECKED_CHARS = 8000


def site_of(url) -> str | None:
    """The site name of an address that is safe to show as a link, or None."""

    if not isinstance(url, str) or len(url) > MAX_URL_CHARS:
        return None

    if any(c.isspace() or not c.isprintable() or c in "\"'<>\\`" for c in url):
        return None

    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".")
        port = parts.port
    except ValueError:
        return None

    if parts.scheme not in ("http", "https") or "@" in parts.netloc or port not in (None, 80, 443):
        return None

    if "." not in host or host.endswith((".local", ".internal", ".localhost")):
        return None

    try:
        ipaddress.ip_address(host)
        return None  # a bare address is never a real source
    except ValueError:
        pass

    if host.rsplit(".", 1)[-1].isdigit():
        return None

    # A name in other alphabets can imitate a known one: show its plain form
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return None

    return host.removeprefix("www.")


def _clean(text, limit: int) -> str:
    return " ".join(clean_for_prompt(str(text or "")[:limit * 3]).split())[:limit]


def merge(lists: list[list[dict]], query: str) -> list[dict]:
    """Best of every service in turn, without repeats, unsafe addresses or
    pages that try to give orders. In the shape of a document excerpt."""

    found: list[dict] = []
    seen: set[str] = set()
    per_site: dict[str, int] = {}
    dropped = 0

    for row in itertools.chain.from_iterable(itertools.zip_longest(*lists)):
        if len(found) >= MAX_RESULTS:
            break

        if not row:
            continue

        url = row.get("url")
        site = site_of(url)

        if not site:
            continue

        raw = strip_hidden_characters(
            f"{str(row.get('title') or '')[:MAX_CHECKED_CHARS]}\n"
            f"{str(row.get('content') or '')[:MAX_CHECKED_CHARS]}"
        )

        # More than is kept is checked: a page that tries it once is not used
        if find_injection(raw):
            dropped += 1
            continue

        title = _clean(row.get("title"), MAX_TITLE_CHARS)
        content = _clean(row.get("content"), MAX_CONTENT_CHARS)

        if not content or find_injection(f"{title} {content}"):
            continue

        parts = urlsplit(url)
        same = f"{site}{parts.path.rstrip('/')}?{parts.query}"

        if same in seen or per_site.get(site, 0) >= MAX_PER_SITE:
            continue

        seen.add(same)
        per_site[site] = per_site.get(site, 0) + 1
        found.append({
            "id": "web-" + hashlib.sha256(url.encode()).hexdigest()[:24],
            "score": 0.0,
            "payload": {
                "role": None,
                "content": content,
                "timestamp": None,
                "filename": site,
                "section_title": title,
                "url": url,
                "source_kind": "web",
                "web_query": query,
            },
        })

    if dropped:
        logger.warning("Dropped %d web page(s) that tried to give instructions", dropped)

    return found
