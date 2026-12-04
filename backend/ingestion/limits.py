"""Limits, status names and error codes for the ingestion service.

One place for every cap and name, so the API, the worker and the tests agree.
The numbers come from the migration plan (sections 6, 15 and 16).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default

    try:
        value = int(raw)
    except ValueError:
        raise RuntimeError(f"{name} must be a whole number.") from None

    if value <= 0:
        raise RuntimeError(f"{name} must be greater than zero.")

    return value


# ---------- Upload ----------

MAX_UPLOAD_MB = _int_env("MAX_UPLOAD_MB", 10)
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
MAX_DOCS_PER_USER = _int_env("MAX_DOCS_PER_USER", 20)

# Per file, by type (MAX_UPLOAD_MB above still caps every file), and per user
MAX_TYPE_BYTES = {
    kind: _int_env(f"MAX_{kind.upper()}_MB", default) * 1024 * 1024
    for kind, default in (("pdf", 10), ("docx", 5), ("txt", 2), ("md", 2), ("image", 5))
}
MAX_TOTAL_BYTES = _int_env("MAX_TOTAL_MB", 100) * 1024 * 1024

ALLOWED_EXTENSIONS = (".pdf", ".docx", ".txt", ".md", ".png", ".jpg", ".jpeg", ".webp")
SOURCE_TYPES = ("pdf", "docx", "txt", "md", "image")

# ---------- Parsing ----------

MAX_PDF_PAGES = 300
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # zip-bomb guard
# Memory follows the number of XML elements, not the bytes: 6 million empty
# paragraphs (a 138 KB file) took over 1 GB. Measured genuine documents: a
# 400-page report has about 240,000 elements, and a text-heavy one at the
# MAX_TEXT_CHARS limit with tiny runs about 420,000.
MAX_DOCX_ELEMENTS = _int_env("MAX_DOCX_ELEMENTS", 1_500_000)
# The child process may not use more than this much address space (Linux only)
PARSE_MEMORY_LIMIT_MB = _int_env("PARSE_MEMORY_LIMIT_MB", 1024)
MAX_TEXT_CHARS = 2_000_000
# Finding the tables of a PDF is slow (pdfplumber). Pages past this many
# seconds use the older, quicker whitespace heuristic instead.
PDF_TABLE_SECONDS = _int_env("PDF_TABLE_SECONDS", 20)
PARSE_TIMEOUT_SECONDS = 60

# ---------- OCR of scanned PDF pages ----------

OCR_ENABLED = os.getenv("OCR_ENABLED", "true").strip().lower() != "false"
OCR_MIN_TEXT_CHARS = 40  # a page with less text than this, and a picture, is a scan
MAX_OCR_PAGES = _int_env("MAX_OCR_PAGES", 30)
OCR_DPI = 200
# Pictures in Word files and on PDF pages with text are read for their words:
# at most this many different ones per document
MAX_PICTURE_OCR = _int_env("MAX_PICTURE_OCR", 10)
# A scanned page with fewer words than this is also described (it is likely a
# picture with a caption)
DESCRIBE_UNDER_CHARS = 200
MAX_OCR_PIXELS = 6_000_000  # a very large page is rendered smaller
OCR_TIME_BUDGET_SECONDS = _int_env("OCR_TIME_BUDGET_SECONDS", 180)
# The OCR engine needs about 700 MB, on top of the parser's own limit
OCR_EXTRA_MEMORY_MB = 1536

# ---------- Picture descriptions (see captions.py) ----------

MAX_IMAGES_PER_DOCUMENT = 20
MIN_IMAGE_PIXELS = 100 * 100
MAX_IMAGE_PIXELS = 25_000_000
MAX_IMAGE_SIDE = 10_000  # also refuses very long, thin pictures
CAPTION_IMAGE_SIDE = 1024
CAPTION_TIMEOUT_SECONDS = 20
CAPTION_TIME_BUDGET_SECONDS = 90
CAPTION_MAX_TOKENS = 700
MAX_CAPTION_CHARS = 2000

# ---------- Chunking ----------

# Chunks stay small so a search finds a precise passage (decision D8, first set
# for the 512 token limit of the earlier model).
HARD_MAX_CHUNK_TOKENS = 480

# My own choice (the plan names the error code but no number): stops one
# huge file from filling Qdrant. Change it here if it is too tight.
MAX_CHUNKS_PER_DOCUMENT = 2000

# ---------- Jobs ----------

JOB_TIMEOUT_SECONDS = _int_env("INGEST_JOB_TIMEOUT_SECONDS", 300)

# ---------- Statuses and stages ----------

PENDING = "pending"
PROCESSING = "processing"
READY = "ready"
FAILED = "failed"
DELETING = "deleting"

STATUSES = (PENDING, PROCESSING, READY, FAILED, DELETING)

STAGES = ("parsing", "analyzing", "chunking", "embedding", "storing")

# A job found abandoned this many times is failed instead of queued again:
# it is most likely what stops the worker
MAX_JOB_ATTEMPTS = _int_env("MAX_JOB_ATTEMPTS", 3)

# ---------- Safe error codes (never a stack trace) ----------

ERR_UNSUPPORTED = "unsupported_or_corrupt"
ERR_TOO_LARGE = "too_large"
ERR_NO_TEXT = "no_text"
ERR_TIMEOUT = "timeout"
ERR_TOO_MANY_CHUNKS = "too_many_chunks"

# ---------- Folders ----------

# Uploaded files wait here for the seconds a job runs, then are deleted.
UPLOAD_DIR = Path(os.getenv("INGEST_UPLOAD_DIR", "").strip() or BASE_DIR / "data" / "uploads")

# ---------- Stage 1: analysis ----------

ANALYSIS_ENABLED = os.getenv("INGEST_ANALYSIS_ENABLED", "true").strip().lower() != "false"
ANALYSIS_MODEL = os.getenv("INGEST_ANALYSIS_MODEL", "").strip() or "openai/gpt-oss-120b"
ANALYSIS_TIMEOUT_SECONDS = 30
ANALYSIS_MAX_TOKENS = 900

# At most this many tokens: skip the LLM and keep the whole text as one chunk (D7)
SINGLE_CHUNK_SKIP_TOKENS = 300
# A single_chunk recommendation above this is refused (guard rail)
SINGLE_CHUNK_MAX_TOKENS = 450

# ---------- Semantic chunking ----------

SEMANTIC_MAX_CHARS = _int_env("INGEST_SEMANTIC_MAX_CHARS", 80000)
SEMANTIC_MAX_SENTENCES = 2000
SEMANTIC_PERCENTILE = min(97, max(80, _int_env("INGEST_SEMANTIC_PERCENTILE", 90)))

# ---------- Embedding ----------

EMBED_BATCH_SIZE = 32
