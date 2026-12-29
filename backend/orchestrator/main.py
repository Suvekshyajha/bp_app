from contextlib import asynccontextmanager

import math
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from history import router as history_router
import account
import account_delete
import admin
import email_checks
import models  # noqa: F401  (registers the tables)
import chat_client
import documents
import ingest_client
import invites
import journal
import live
import budgets
import spaces
import study
import records
import routes
import security_headers
import websocket
from auth import ALLOWED_ORIGINS, warn_about_admin_emails
from body_limit import BodyLimitMiddleware
from origin_check import cookie_is_cross_site, needs_check, origin_allowed
from rate_limit import API_LIMIT_EXEMPT_PATHS, api_ip_limiter, client_ip
from database import Base, engine
import relay_worker
import recurring
import reminders
import timed_work
from common import metrics
from common.database import create_schema
from common.log import set_request_id, setup_logging
import logging
import time

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    email_checks.require_mail_server()
    create_schema(engine, Base.metadata)
    warn_about_admin_emails()

    # The retriever's records calls reach the records service through this worker, and only through it
    relay_worker.start()
    # Finishes the deletion of accounts, also one a restart interrupted
    account_delete.start()
    # Reminders that are due, each minute
    timed_work.start()
    # What other orchestrators have to tell the pages connected here (only with REDIS_URL)
    live.start()
    # Counts and times only (port 9105, METRICS_PORT=0 turns it off): shows the calls it makes to the records service
    metrics_server = metrics.start(9105, "orchestrator")

    yield
    await timed_work.stop()
    await live.stop()
    await account_delete.stop()
    await relay_worker.stop()

    if metrics_server is not None:
        metrics_server.shutdown()
    # Close the gRPC channel to the chat service
    await chat_client.close()
    # ...and the one to the ingestion service
    await ingest_client.close()


# Must run before the first request
setup_logging("orchestrator")


# The API description is for development: off unless API_DOCS=true
API_DOCS = os.getenv("API_DOCS", "false").strip().lower() == "true"

app = FastAPI(
    title="Chat orchestrator",
    lifespan=lifespan,
    docs_url="/docs" if API_DOCS else None,
    redoc_url="/redoc" if API_DOCS else None,
    openapi_url="/openapi.json" if API_DOCS else None,
)

# [trace-middleware] one id per request, one result line per request
@app.middleware("http")
async def trace_requests(request: Request, call_next):
    rid = set_request_id(request.headers.get("x-request-id"))
    started = time.monotonic()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("%s %s crashed", request.method, request.url.path)
        raise
    ms = int((time.monotonic() - started) * 1000)
    level = logging.WARNING if response.status_code >= 400 else logging.INFO
    logger.log(level, "%s %s -> %d (%d ms)",
               request.method, request.url.path, response.status_code, ms)
    response.headers["X-Request-ID"] = rid
    return response


@app.middleware("http")
async def limit_requests_per_address(request: Request, call_next):
    """At most API_IP_LIMIT API requests per IP address per window. Added
    before CORS, so a 429 still carries the CORS headers the browser needs
    to read it."""

    path = request.url.path

    if (
        path.startswith("/api/")
        and path not in API_LIMIT_EXEMPT_PATHS
        and request.method != "OPTIONS"
    ):
        allowed, retry_after = api_ip_limiter.allow(client_ip(request))

        if not allowed:
            wait = max(1, math.ceil(retry_after))
            return JSONResponse(
                status_code=429,
                content={"detail": f"Too many requests. Please wait {wait} seconds and try again."},
                headers={"Retry-After": str(wait)},
            )

    return await call_next(request)


class _WithoutQuery(logging.Filter):
    """Uvicorn's access line holds the whole address; what a user searched
    for (?q=...) must not be logged."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) == 5:
            args = list(record.args)
            args[2] = str(args[2]).split("?", 1)[0]
            record.args = tuple(args)

        return True


logging.getLogger("uvicorn.access").addFilter(_WithoutQuery())


@app.middleware("http")
async def check_origin(request: Request, call_next):
    """Refuse POST, PUT, PATCH and DELETE from other websites (CSRF; see
    origin_check.py). Same Origin rule as the WebSocket."""

    if needs_check(request.method, request.url.path) and not origin_allowed(
        request.headers, cookie_is_cross_site()
    ):
        logger.warning(
            "Request refused: origin not allowed: %s %s origin=%s",
            request.method, request.url.path, request.headers.get("origin", "-"),
        )
        return JSONResponse(status_code=403, content={"detail": "Origin not allowed"})

    return await call_next(request)


@app.exception_handler(StarletteHTTPException)
async def log_http_error(request: Request, error: StarletteHTTPException):
    """One log line for every refused request: status, route, user and the
    message the browser gets. Routes raise HTTPException without logging."""

    # The route template (/api/documents/{document_id}), not the ids
    path = request.url.path
    for name, value in request.path_params.items():
        path = path.replace(f"/{value}", f"/{{{name}}}")
    level = logging.ERROR if error.status_code >= 500 else logging.WARNING
    logger.log(
        level, "%s %s refused: status=%d user=%s detail=%s",
        request.method, path, error.status_code,
        getattr(request.state, "user_id", "-"), error.detail,
    )
    return await http_exception_handler(request, error)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    """What is wrong with a request, without repeating what was sent: it can hold a password, or text
    that cannot be encoded in the answer."""

    problems = [{"type": item["type"], "loc": item["loc"], "msg": item["msg"]} for item in error.errors()]

    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(problems)})


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    security_headers.add(response.headers, request.url.path in ("/docs", "/redoc"))
    return response


# Added before CORS, so a 413 still carries the CORS headers
app.add_middleware(BodyLimitMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,  # the session cookie
    allow_methods=["*"],
    allow_headers=["*"],
)

# The frontend calls /api/health, /api/me, /api/login ...
app.include_router(routes.router, prefix="/api")

# The user's own account: /api/verify-email ...
app.include_router(account.router, prefix="/api")

# Chat list and message history: /api/conversations ...
app.include_router(history_router, prefix="/api")

# Documents: /api/documents ...
app.include_router(documents.router, prefix="/api")

# Journal: /api/journal ...
app.include_router(journal.router, prefix="/api")

# Tracker: /api/records ...
app.include_router(records.router, prefix="/api")

# List budgets: /api/budgets ...
app.include_router(budgets.router, prefix="/api")

# Study cards: /api/study ...
app.include_router(study.router, prefix="/api")

# Spaces: /api/spaces ...
app.include_router(spaces.router, prefix="/api")

# Reminders: /api/reminders ...
app.include_router(reminders.router, prefix="/api")

# Recurring expenses: /api/recurring ...
app.include_router(recurring.router, prefix="/api")

# The administrator's routes: only accounts made administrator with make_admin.py reach them
app.include_router(admin.router, prefix="/api")
app.include_router(invites.router, prefix="/api")

# WebSocket: /ws/chat
app.include_router(websocket.router)