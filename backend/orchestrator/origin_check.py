"""CSRF protection for HTTP requests that change data.

Deployed, the session cookie is SameSite=none (frontend and API are on
different sites), so the browser sends it with requests from any website.
CORS only stops other sites from reading responses; a plain form POST (for
example a multipart upload) needs no preflight and would still go through.
So every POST, PUT, PATCH and DELETE must come from ALLOWED_ORIGINS, the same
rule the WebSocket already applies.
"""

from collections.abc import Mapping
from urllib.parse import urlsplit

import auth

CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _origin_of(url: str) -> str | None:
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


def origin_allowed(headers: Mapping[str, str], cross_site_cookie: bool) -> bool:
    """Whether a data-changing request with these headers may go ahead.

    Uses Origin, or the origin part of Referer when Origin is missing.
    With neither header: refused when the cookie is sent cross-site (a
    browser always sends Origin on a cross-site POST, so only non-browser
    clients lack both), allowed otherwise so local tools and tests work.
    """

    origin = headers.get("origin")
    if origin is None:
        referer = headers.get("referer")
        if referer is None:
            return not cross_site_cookie
        origin = _origin_of(referer)
        if origin is None:
            return False

    return origin.rstrip("/") in auth.ALLOWED_ORIGINS


def needs_check(method: str, path: str) -> bool:
    return method in CHANGING_METHODS and path.startswith("/api/")


def cookie_is_cross_site() -> bool:
    # Read at request time so tests can change it
    return auth.COOKIE_SAMESITE == "none"
