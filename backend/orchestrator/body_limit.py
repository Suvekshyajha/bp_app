"""A size limit for request bodies.

JSON requests here are small, but the body is read into memory before any
login check, so a few huge ones could exhaust the host. Every request is
limited to MAX_BODY_BYTES, counting the bytes that really arrive (a missing or
false Content-Length does not help). The document upload has its own, larger
limit in documents.py and is left alone.
"""

import os

from starlette.responses import JSONResponse

MAX_BODY_BYTES = int(os.getenv("MAX_BODY_BYTES", str(64 * 1024)))
UPLOAD_PATH = "/api/documents"


class BodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or (
            scope["method"] == "POST" and scope["path"].rstrip("/") == UPLOAD_PATH
        ):
            return await self.app(scope, receive, send)

        async def refuse():
            response = JSONResponse(status_code=413, content={"detail": "The request is too large."})
            await response(scope, receive, send)

        declared = dict(scope["headers"]).get(b"content-length", b"")

        if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
            return await refuse()

        # Read at most the limit, then hand the same bytes to the app
        messages = []
        size = 0

        while True:
            message = await receive()
            messages.append(message)

            if message["type"] != "http.request":
                break

            size += len(message.get("body", b""))

            if size > MAX_BODY_BYTES:
                return await refuse()

            if not message.get("more_body"):
                break

        async def replay():
            return messages.pop(0) if messages else await receive()

        await self.app(scope, replay, send)
