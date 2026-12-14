"""The search services. Only these four fixed addresses are ever contacted:
the services send the page text themselves, so this app never opens a link
that came from the internet.

Neither the query nor a key is logged. Redirects are not followed, replies are
size limited, and a failing service gives an empty list.
"""

import asyncio
import json
import logging
import os
from urllib.parse import quote, urlsplit

import httpx

from common import resilience

logger = logging.getLogger("websearch")

# These libraries log request addresses, and two services take the query there
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

TIMEOUT_SECONDS = float(os.getenv("WEB_TIMEOUT_SECONDS", "8"))
MAX_REPLY_BYTES = 1_000_000
PER_SERVICE = 4
USER_AGENT = "InfoMate/1.0"

_transport = None  # tests put a fake here


def _service(url: str) -> str:
    """tavily, exa, wikipedia, duckduckgo: the name each service is counted under."""

    parts = (urlsplit(url).hostname or "web").split(".")

    return parts[-2] if len(parts) > 1 else parts[0]


async def _json(client: httpx.AsyncClient, method: str, url: str, **options) -> dict:
    # Counted and limited per service, and refused at once while one keeps failing
    async with resilience.provider(_service(url)).call("search") as call:
        return await _fetch(client, method, url, call, **options)


async def _fetch(client: httpx.AsyncClient, method: str, url: str, call, **options) -> dict:
    async with client.stream(method, url, **options) as response:
        call.status(response.status_code)

        if response.status_code != 200:
            raise ValueError(f"status {response.status_code}")

        # Unpacking happens before the size can be checked, so none is allowed
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            raise ValueError("compressed reply")

        body = bytearray()

        async for chunk in response.aiter_bytes():
            body += chunk

            if len(body) > MAX_REPLY_BYTES:
                raise ValueError("reply too large")

    data = json.loads(bytes(body))

    if not isinstance(data, dict):
        raise ValueError("unexpected reply")

    return data


def _items(rows, text_key: str) -> list[dict]:
    return [
        {"url": row.get("url"), "title": row.get("title"), "content": row.get(text_key)}
        for row in rows[:PER_SERVICE] if isinstance(row, dict)
    ]


async def _tavily(client, query: str, key: str) -> list[dict]:
    data = await _json(
        client, "POST", "https://api.tavily.com/search",
        headers={"Authorization": f"Bearer {key}"},
        json={"query": query, "max_results": PER_SERVICE, "search_depth": "basic"},
    )
    return _items(data["results"], "content")


async def _exa(client, query: str, key: str) -> list[dict]:
    data = await _json(
        client, "POST", "https://api.exa.ai/search",
        headers={"x-api-key": key},
        json={"query": query, "numResults": PER_SERVICE,
              "contents": {"text": {"maxCharacters": 2000}}},
    )
    return _items(data["results"], "text")


async def _wikipedia(client, query: str, key: str) -> list[dict]:
    # Wikipedia refuses clients that give no contact (its robot policy)
    contact = " ".join(os.getenv("WEB_CONTACT", "").split())
    agent = f"{USER_AGENT} ({contact})" if contact else USER_AGENT
    data = await _json(
        client, "GET", "https://en.wikipedia.org/w/api.php",
        headers={"User-Agent": agent},
        params={"action": "query", "format": "json", "generator": "search",
                "gsrsearch": query, "gsrlimit": 3, "prop": "extracts",
                "exintro": 1, "explaintext": 1, "exlimit": 3},
    )
    pages = (data.get("query") or {}).get("pages") or {}

    return [
        {
            "url": "https://en.wikipedia.org/wiki/" + quote(str(page.get("title", "")).replace(" ", "_")),
            "title": page.get("title"),
            "content": page.get("extract"),
        }
        for page in sorted(pages.values(), key=lambda p: p.get("index", 0))
    ]


async def _duckduckgo(client, query: str, key: str) -> list[dict]:
    """The official Instant Answer API: a short summary, often nothing."""

    data = await _json(
        client, "GET", "https://api.duckduckgo.com/",
        params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
    )

    if not data.get("AbstractText"):
        return []

    return [{"url": data.get("AbstractURL"), "title": data.get("Heading"),
             "content": data["AbstractText"]}]


# name, function, the variable holding its key (None = needs no key)
SERVICES = (
    ("tavily", _tavily, "TAVILY_API_KEY"),
    ("exa", _exa, "EXA_API_KEY"),
    ("wikipedia", _wikipedia, None),
    ("duckduckgo", _duckduckgo, None),
)


async def _one(client, name, call, query: str, key: str) -> list[dict]:
    try:
        # A limit on the whole call: a reply sent drop by drop ends too
        return await asyncio.wait_for(call(client, query, key), TIMEOUT_SECONDS)
    except Exception as error:
        # Only the kind: an error text can hold the address with the query
        logger.warning("Web service %s failed (%s)", name, type(error).__name__)
        return []


async def search(query: str) -> list[list[dict]]:
    """One list per service that is set up, asked at the same time."""

    wanted = [
        (name, call, os.getenv(variable, "").strip() if variable else "")
        for name, call, variable in SERVICES
        if not variable or os.getenv(variable, "").strip()
    ]

    async with httpx.AsyncClient(
        timeout=TIMEOUT_SECONDS, follow_redirects=False,
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
        transport=_transport,
    ) as client:
        return list(await asyncio.gather(
            *(_one(client, name, call, query, key) for name, call, key in wanted)
        ))
