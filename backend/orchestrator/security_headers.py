"""Headers that tell the browser to be strict with the API's replies."""

import auth

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    # Replies can hold a user's chats: nothing may keep a copy
    "Cache-Control": "no-store",
}


def add(headers, docs_page: bool) -> None:
    """Add what a reply does not set itself."""

    for name, value in HEADERS.items():
        # The documentation page loads its own scripts
        if docs_page and name == "Content-Security-Policy":
            continue

        if name not in headers:
            headers[name] = value

    # Only where the site is known to be reached over https
    if auth.COOKIE_SECURE:
        headers["Strict-Transport-Security"] = "max-age=31536000"
