"""Turn an uploaded file into typed blocks (heading, paragraph, list, table, code).

Rules for each file type are in the migration plan, section 15.1. The parser
never claims a structure the text does not show: a PDF has no real headings,
so only a clear short title-like line on its own becomes one.

Two entry points:
- parse_file()      does the work. It must run in a child process.
- parse_in_child()  runs parse_file() in a child process with a timeout.

The libraries (pypdf, python-docx) are imported inside the functions that need
them, so the API process can use check_file_signature() without loading them.
Any library error is turned into a short safe code, never a stack trace.
"""

import io
import logging
import multiprocessing
import os
import re
import sys
import time
import zipfile
from xml.etree import ElementTree

import captions
import image_guard
import limits
import ocr
import picture_text
import table_layout
from doc_model import Block, ParsedDocument, assign_section_paths
from pdf_media import PdfMedia
from pictures import Collector


class ParseError(Exception):
    """The file cannot be used. `code` is one of the safe codes in limits.py."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


_EXTENSION_TO_TYPE = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "md",
                      ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image"}


def source_type_from_filename(filename: str) -> str | None:
    extension = os.path.splitext(filename.lower())[1]
    return _EXTENSION_TO_TYPE.get(extension)


# ---------- Checks that do not need a parsing library ----------

def _read_text(path: str) -> str:
    with open(path, "rb") as file:
        raw = file.read()

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ParseError(limits.ERR_UNSUPPORTED) from None

    if len(text) > limits.MAX_TEXT_CHARS:
        raise ParseError(limits.ERR_TOO_LARGE)

    return text.replace("\r\n", "\n").replace("\r", "\n")


def check_file_signature(path: str, source_type: str) -> None:
    """Check the real content, not just the extension (a .exe renamed to .pdf).

    PDF starts with %PDF-. DOCX is a zip that holds word/document.xml. Text
    must decode as UTF-8 after the BOM is removed.
    """

    try:
        if source_type == "pdf":
            with open(path, "rb") as file:
                if file.read(5) != b"%PDF-":
                    raise ParseError(limits.ERR_UNSUPPORTED)

        elif source_type == "docx":
            if not zipfile.is_zipfile(path):
                raise ParseError(limits.ERR_UNSUPPORTED)
            with zipfile.ZipFile(path) as archive:
                if "word/document.xml" not in archive.namelist():
                    raise ParseError(limits.ERR_UNSUPPORTED)

        elif source_type in ("txt", "md"):
            _read_text(path)

        elif source_type == "image":
            try:
                image_guard.check(path)
            except image_guard.BadImage as error:
                code = limits.ERR_TOO_LARGE if error.too_large else limits.ERR_UNSUPPORTED
                raise ParseError(code) from None

        else:
            raise ParseError(limits.ERR_UNSUPPORTED)

    except ParseError:
        raise
    except Exception:
        raise ParseError(limits.ERR_UNSUPPORTED) from None


# ---------- Shared helpers ----------

def _split_segments(lines: list[str]) -> list[list[str]]:
    """Group lines into runs separated by blank lines."""

    segments: list[list[str]] = []
    current: list[str] = []

    for line in lines:
        if line.strip():
            current.append(line.rstrip())
        elif current:
            segments.append(current)
            current = []

    if current:
        segments.append(current)

    return segments


_PLAIN_LIST_LINE = re.compile(r"^\s*[-*]\s+\S")


def _paragraphs_and_lists(lines: list[str], page: int | None = None) -> list[Block]:
    """Lines with no blank line inside: runs of list lines and runs of others."""

    blocks: list[Block] = []
    run: list[str] = []
    run_is_list = False

    def flush() -> None:
        if run:
            kind = "list" if run_is_list else "paragraph"
            blocks.append(Block(kind, "\n".join(s.strip() for s in run), page=page))
            run.clear()

    for line in lines:
        is_list = bool(_PLAIN_LIST_LINE.match(line))
        if run and is_list != run_is_list:
            flush()
        run_is_list = is_list
        run.append(line)

    flush()
    return blocks


# ---------- txt ----------

def _parse_txt(path: str) -> tuple[list[Block], int | None]:
    blocks: list[Block] = []

    for segment in _split_segments(_read_text(path).split("\n")):
        blocks.extend(_paragraphs_and_lists(segment))

    return blocks, None


# ---------- md ----------

# No pattern here may hold two runs of spaces with only optional parts between them: on a line of 100,000
# spaces it would try every way to share them out, and one small file would keep the only worker busy.
_MD_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+")
_MD_FENCE = re.compile(r"^\s*(```|~~~)")
_MD_LIST = re.compile(r"^\s*(?:[-*]|\d+\.)\s+\S")
_MD_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?$")  # for a line without outer spaces


def _md_heading_text(rest: str) -> str:
    """The text of a heading line after its "#" marks, without closing marks ("## Title ##"; "C#" keeps its own)."""

    rest = rest.strip()
    title = rest.rstrip("#")

    return title.rstrip() if title != title.rstrip() else rest


def _md_row(line: str) -> str:
    line = line.strip().replace("\\|", "¦")  # an escaped pipe is part of its cell
    return " | ".join(cell.strip() for cell in line.strip("|").split("|"))


def _parse_md(path: str) -> tuple[list[Block], int | None]:
    lines = _read_text(path).split("\n")
    blocks: list[Block] = []
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append(Block("paragraph", "\n".join(paragraph)))
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]

        if not line.strip():
            flush_paragraph()
            i += 1
            continue

        fence = _MD_FENCE.match(line)
        if fence:
            flush_paragraph()
            marker = fence.group(1)
            i += 1
            code: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith(marker):
                code.append(lines[i])
                i += 1
            i += 1  # the closing fence (or the end of the file)
            text = "\n".join(code).strip("\n")
            if text.strip():
                blocks.append(Block("code", text))
            continue

        heading = _MD_HEADING.match(line)
        if heading:
            flush_paragraph()
            title = _md_heading_text(line[heading.end():])
            if title:
                blocks.append(Block("heading", title, level=len(heading.group(1))))
            i += 1
            continue

        is_table = (
            "|" in line
            and i + 1 < len(lines)
            and "|" in lines[i + 1]
            and bool(_MD_TABLE_SEPARATOR.match(lines[i + 1].strip()))
        )
        if is_table:
            flush_paragraph()
            rows = [_md_row(line)]
            i += 2  # the header and the ---|--- line
            while i < len(lines) and lines[i].strip() and "|" in lines[i]:
                rows.append(_md_row(lines[i]))
                i += 1
            blocks.append(Block("table", "\n".join(rows)))
            continue

        if _MD_LIST.match(line):
            flush_paragraph()
            items: list[str] = []
            while i < len(lines) and lines[i].strip() and (
                _MD_LIST.match(lines[i]) or lines[i][:1].isspace()
            ):
                items.append(lines[i].strip())
                i += 1
            blocks.append(Block("list", "\n".join(items)))
            continue

        paragraph.append(line.strip())
        i += 1

    flush_paragraph()
    return blocks, None


# ---------- docx ----------

_HEADING_STYLE = re.compile(r"^heading\s+(\d)$", re.IGNORECASE)


def _docx_heading_level(style_name: str) -> int | None:
    if style_name.strip().lower() == "title":
        return 1

    match = _HEADING_STYLE.match(style_name.strip())
    if match:
        return min(max(int(match.group(1)), 1), 6)

    return None


def _looks_like_xml(head: bytes) -> bool:
    """By content, not by name: the file itself says what each part is."""

    if head.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00<")):
        return True

    return head.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<")


def _check_docx_elements(path: str) -> None:
    """Count the XML elements of every part without building a tree, and
    refuse a file with too many: the trees python-docx builds are what uses the
    memory, and a tiny file can hold millions of elements in any part."""

    count = 0

    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            with archive.open(info) as stream:
                if not _looks_like_xml(stream.read(64)):
                    continue

            with archive.open(info) as stream:
                try:
                    for _event, element in ElementTree.iterparse(stream, events=("end",)):
                        count += 1
                        element.clear()  # keeps the memory flat while counting

                        if count > limits.MAX_DOCX_ELEMENTS:
                            raise ParseError(limits.ERR_TOO_LARGE)
                except ElementTree.ParseError:
                    if info.filename == "word/document.xml":
                        raise  # python-docx could not read it either


def _has_picture(element) -> bool:
    return any(child.tag.rsplit("}", 1)[-1] == "blip" for child in element.iter())


def _use_docx_pictures(element, document, collector, reader, blocks: list[Block]) -> None:
    """The pictures inside one paragraph or table, in the order they appear:
    kept for a description, and their words read."""

    from PIL import Image

    after = len(blocks)  # a description goes before the words read from it
    found: list[Block] = []

    for child in element.iter():
        if child.tag.rsplit("}", 1)[-1] != "blip":
            continue

        try:
            key = next(value for name, value in child.attrib.items() if name.endswith("}embed"))
            with Image.open(io.BytesIO(document.part.related_parts[key].blob),
                            formats=image_guard.EMBEDDED_FORMATS) as image:
                if collector is not None and not collector.full and collector.wants_size(*image.size):
                    collector.add(image, None, after)

                found.extend(reader.read(image.size, lambda: image.convert("RGB"), None))
        except Exception:
            continue

    blocks.extend(found)


def _parse_docx(path: str, parsed: ParsedDocument) -> tuple[list[Block], int | None]:
    # Zip-bomb guard: check the unpacked size BEFORE python-docx reads it
    with zipfile.ZipFile(path) as archive:
        unpacked = sum(info.file_size for info in archive.infolist())
    if unpacked > limits.MAX_DOCX_UNCOMPRESSED_BYTES:
        raise ParseError(limits.ERR_TOO_LARGE)

    _check_docx_elements(path)

    from docx import Document as DocxDocument
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = DocxDocument(path)
    reader = picture_text.Reader()
    blocks: list[Block] = []
    list_items: list[str] = []

    collector = Collector() if captions.wanted() else None

    def flush_list() -> None:
        if list_items:
            blocks.append(Block("list", "\n".join(list_items)))
            list_items.clear()

    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]

        has_picture = (collector is not None or reader.open) and _has_picture(child)

        if tag == "p":
            paragraph = Paragraph(child, document)
            text = paragraph.text.strip()
            if not text:
                if has_picture:
                    flush_list()
                    _use_docx_pictures(child, document, collector, reader, blocks)
                continue

            try:
                style_name = paragraph.style.name or ""
            except Exception:
                style_name = ""

            level = _docx_heading_level(style_name)
            if level:
                flush_list()
                blocks.append(Block("heading", text, level=level))
            elif style_name.lower().startswith("list"):
                list_items.append(text)
            else:
                flush_list()
                blocks.append(Block("paragraph", text))

        elif tag == "tbl":
            flush_list()
            rows: list[str] = []
            for row in Table(child, document).rows:
                cells: list[str] = []
                previous = None
                for cell in row.cells:
                    if cell._tc is previous:  # a merged cell shows up twice
                        continue
                    previous = cell._tc
                    cells.append(table_layout.clean_cell(cell.text))
                if any(cells):
                    rows.append(" | ".join(cells))
            if rows:
                blocks.append(Block("table", "\n".join(rows)))

        if has_picture:
            flush_list()
            _use_docx_pictures(child, document, collector, reader, blocks)

    flush_list()
    if collector is not None:
        parsed.images.extend(collector.images)
    if not blocks and _has_picture(document.element.body):
        parsed.picture_pages.append(None)
    return blocks, None


# ---------- pdf ----------

_SMALL_WORDS = {"a", "an", "the", "of", "in", "on", "and", "or", "for", "to", "at", "by", "with", "vs"}


def _looks_like_pdf_heading(line: str) -> bool:
    """A short line, ALL CAPS or Title Case, with no final period."""

    text = line.strip()
    if not text or len(text) > 80 or text.endswith("."):
        return False
    if not any(character.isalpha() for character in text):
        return False
    if text.isupper():
        return True

    words = text.split()
    if len(words) > 12 or not words[0][:1].isupper():
        return False

    for word in words:
        first = word[:1]
        if first.isalpha() and not first.isupper() and word.lower() not in _SMALL_WORDS:
            return False

    return True


_TABLE_GAP = re.compile(r"\t| {2,}")


def _is_table_line(line: str) -> bool:
    """Several runs of two or more spaces (or tabs) inside the line."""

    return len(_TABLE_GAP.findall(line.strip())) >= 2


def _pdf_segment_blocks(lines: list[str], page: int) -> list[Block]:
    if len(lines) == 1 and _looks_like_pdf_heading(lines[0]):
        return [Block("heading", lines[0].strip(), page=page, level=1)]

    blocks: list[Block] = []
    text_lines: list[str] = []
    table_lines: list[str] = []

    def flush_text() -> None:
        if text_lines:
            blocks.append(
                Block("paragraph", "\n".join(s.strip() for s in text_lines), page=page)
            )
            text_lines.clear()

    def flush_table() -> None:
        # A table needs 3 or more lines in a row, otherwise it is plain text
        cells = [
            [table_layout.clean_cell(cell) for cell in _TABLE_GAP.split(row.strip())]
            for row in table_lines
        ]
        if len(table_lines) >= 3 and table_layout.looks_like_table(cells):
            flush_text()
            rows = [" | ".join(row) for row in cells]
            blocks.append(Block("table", "\n".join(rows), page=page))
        else:
            text_lines.extend(table_lines)
        table_lines.clear()

    for line in lines:
        if _is_table_line(line):
            table_lines.append(line)
        else:
            flush_table()
            text_lines.append(line)

    flush_table()
    flush_text()
    return blocks


def _pdf_tables(plumber_page) -> list[tuple[float, float, float, float, str]]:
    """The tables of one page, top to bottom, as (top, bottom, left, right,
    text): rows joined by newline and cells by " | ", header first. pdfplumber finds them
    from the ruling lines. A one-row or one-column "table" is not a table."""

    found = []

    for table in plumber_page.find_tables():
        rows = [[table_layout.clean_cell(cell) for cell in row] for row in table.extract()]
        rows = [row for row in rows if any(row)]

        if len(rows) < 2 or max(len(row) for row in rows) < 2:
            continue

        left, top, right, bottom = table.bbox
        found.append((top, bottom, left, right, "\n".join(" | ".join(row) for row in rows)))

    # Tables with no drawn lines, from where the remaining words sit
    ruled = [(top, bottom, left, right) for top, bottom, left, right, _ in found]
    words = [
        (w["x0"], w["x1"], w["top"], w["bottom"], w["text"])
        for w in plumber_page.extract_words()
        if not any(
            top <= (w["top"] + w["bottom"]) / 2 <= bottom and left <= (w["x0"] + w["x1"]) / 2 <= right
            for top, bottom, left, right in ruled
        )
    ]
    found.extend(table_layout.find(words))

    return sorted(found)


def _pdf_page_with_tables(plumber_page, tables, number: int) -> tuple[list[Block], int]:
    """Blocks of a page that has tables: the text outside the tables goes
    through the usual paragraph logic, each table is a table block, top to
    bottom. Text beside a table comes after it. Returns the blocks and the characters read."""

    blocks: list[Block] = []
    characters = 0
    cursor = 0.0
    height = float(plumber_page.height)
    width = float(plumber_page.width)

    def outside_tables(character, top: float, bottom: float) -> bool:
        # By the middle of the character, so a line crossing the edge of a
        # band is read once and never lost
        x = (character["x0"] + character["x1"]) / 2
        y = (character["top"] + character["bottom"]) / 2

        if not (0 <= x <= width and top <= y < bottom):
            return False

        return not any(
            t <= y <= b and left <= x <= right for t, b, left, right, _ in tables
        )

    def text_between(top: float, bottom: float) -> None:
        nonlocal characters

        top, bottom = max(top, 0.0), min(bottom, height)

        if bottom - top < 1:
            return

        region = plumber_page.filter(
            lambda item: item.get("object_type") == "char" and outside_tables(item, top, bottom)
        )
        text = region.extract_text() or ""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        characters += len(text)

        for segment in _split_segments(text.split("\n")):
            blocks.extend(_pdf_segment_blocks(segment, number))

    for top, bottom, _, _, text in tables:
        text_between(cursor, top)
        characters += len(text)
        blocks.append(Block("table", text, page=number))
        text_between(max(cursor, top), bottom)  # beside the table
        cursor = max(cursor, bottom)

    text_between(cursor, height)
    return blocks, characters


def _pdf_page_by_text(page, number: int, blocks: list[Block], total_chars: int) -> int:
    """The page read as plain text, tables guessed from the spacing. Adds its
    blocks to `blocks` and returns the new character total."""

    text = (page.extract_text() or "").replace("\r\n", "\n").replace("\r", "\n")

    total_chars += len(text)
    if total_chars > limits.MAX_TEXT_CHARS:
        raise ParseError(limits.ERR_TOO_LARGE)

    for segment in _split_segments(text.split("\n")):
        blocks.extend(_pdf_segment_blocks(segment, number))

    return total_chars


def _parse_pdf(path: str, parsed: ParsedDocument) -> tuple[list[Block], int | None]:
    from pypdf import PdfReader

    reader = PdfReader(path)
    if reader.is_encrypted:
        raise ParseError(limits.ERR_UNSUPPORTED)

    page_count = len(reader.pages)
    if page_count > limits.MAX_PDF_PAGES:
        raise ParseError(limits.ERR_TOO_LARGE)

    blocks: list[Block] = []
    total_chars = 0

    # Tables come from pdfplumber, within a time budget. A page it fails on, or
    # a page past the budget, reads the page the old way (whitespace heuristic).
    plumber = None
    started = time.monotonic()

    try:
        if limits.PDF_TABLE_SECONDS > 0:
            import pdfplumber

            plumber = pdfplumber.open(path)
    except Exception:
        plumber = None

    media = PdfMedia(path, parsed, captions.wanted())

    try:
        for number, page in enumerate(reader.pages, start=1):
            start = len(blocks)
            # Time spent on OCR does not count against the table budget
            spent = time.monotonic() - started - media.ocr_seconds

            if plumber is not None and spent < limits.PDF_TABLE_SECONDS:
                try:
                    plumber_page = plumber.pages[number - 1]
                    tables = _pdf_tables(plumber_page)

                    if tables:
                        page_blocks, characters = _pdf_page_with_tables(plumber_page, tables, number)
                        total_chars += characters

                        if total_chars > limits.MAX_TEXT_CHARS:
                            raise ParseError(limits.ERR_TOO_LARGE)

                        blocks.extend(page_blocks)
                        plumber_page.flush_cache()
                        media.page(number, blocks, start)
                        continue

                    plumber_page.flush_cache()
                except ParseError:
                    raise
                except Exception:
                    # Only this page is read the old way
                    del blocks[start:]

            total_chars = _pdf_page_by_text(page, number, blocks, total_chars)
            media.page(number, blocks, start)
    finally:
        media.finish()
        if plumber is not None:
            plumber.close()

    return blocks, page_count


# ---------- picture files ----------

def _parse_image(path: str, parsed: ParsedDocument) -> tuple[list[Block], None]:
    """A picture on its own: its words are read here, and a clean copy is kept
    for the vision model to describe."""

    try:
        image = image_guard.load(path)
    except image_guard.BadImage as error:
        raise ParseError(limits.ERR_TOO_LARGE if error.too_large else limits.ERR_UNSUPPORTED) from None

    parsed.picture_pages = [None]
    blocks: list[Block] = []

    if captions.wanted():
        collector = Collector()
        collector.add(image.copy(), None, 0)
        parsed.images = collector.images

    if limits.OCR_ENABLED:
        smaller = image.copy()
        scale = (limits.MAX_OCR_PIXELS / (image.width * image.height)) ** 0.5

        if scale < 1:
            smaller = image.resize((max(1, int(image.width * scale)), max(1, int(image.height * scale))))

        try:
            blocks = picture_text.blocks_from(ocr.ocr_page(smaller), None)
        except Exception:
            blocks = []  # the description may still work

    return blocks, None


# ---------- Entry points ----------

_PARSERS = {
    "txt": _parse_txt,
    "md": _parse_md,
    "docx": _parse_docx,
    "pdf": _parse_pdf,
    "image": _parse_image,
}


def parse_file(path: str, source_type: str) -> ParsedDocument:
    """Parse one file. Raises ParseError with a safe code, nothing else."""

    if source_type not in _PARSERS:
        raise ParseError(limits.ERR_UNSUPPORTED)

    check_file_signature(path, source_type)

    parsed = ParsedDocument(blocks=[], source_type=source_type, page_count=None)

    try:
        extra = (parsed,) if source_type in ("pdf", "docx", "image") else ()
        blocks, page_count = _PARSERS[source_type](path, *extra)
    except ParseError:
        raise
    except Exception:
        # Library messages can hold file content, so none of it is passed on
        raise ParseError(limits.ERR_UNSUPPORTED) from None

    if sum(len(block.text) for block in blocks) > limits.MAX_TEXT_CHARS:
        raise ParseError(limits.ERR_TOO_LARGE)

    assign_section_paths(blocks)
    parsed.blocks, parsed.page_count = blocks, page_count
    return parsed


def _uses_ocr(source_type: str) -> bool:
    return source_type in ("pdf", "docx", "image") and limits.OCR_ENABLED


def parse_timeout(source_type: str) -> float:
    """How long the parser child may take. A PDF with scans needs more."""

    if _uses_ocr(source_type):
        # 30 s more: loading the engine, and the page that crosses the budget
        return limits.PARSE_TIMEOUT_SECONDS + limits.OCR_TIME_BUDGET_SECONDS + 30

    return limits.PARSE_TIMEOUT_SECONDS


logger = logging.getLogger(__name__)


def _limit_windows(size: int) -> None:
    if sys.platform != "win32" or multiprocessing.parent_process() is None:
        return  # never the service itself

    import windows_cap

    if not windows_cap.limit_current_process(size):
        logger.warning("Could not limit the parser process.")


def _limit_memory(source_type: str) -> None:
    """Cap the child's memory so a hostile file cannot take the whole machine.
    On Windows the child also may not start other programs."""

    extra = limits.OCR_EXTRA_MEMORY_MB if _uses_ocr(source_type) else 0
    size = (limits.PARSE_MEMORY_LIMIT_MB + extra) * 1024 * 1024

    try:
        import resource
    except ImportError:
        _limit_windows(size)
        return

    try:
        resource.setrlimit(resource.RLIMIT_AS, (size, size))
    except (ValueError, OSError):
        pass


# Names of settings that hold a secret
_SECRET_NAME = re.compile(r"(KEYS?|TOKEN|SECRET|PASSWORD|DATABASE_URL)$", re.IGNORECASE)


def _drop_secrets() -> None:
    """Removes keys and passwords from this process's environment. A parser
    flaw could still read memory: this narrows what is easy to take, it is
    not a sandbox."""

    if multiprocessing.parent_process() is None:
        return  # not a child: these are the service's own settings

    for name in [n for n in os.environ if _SECRET_NAME.search(n)]:
        del os.environ[name]


def _child_main(connection, path: str, source_type: str) -> None:
    _drop_secrets()
    _limit_memory(source_type)

    try:
        connection.send(("ok", parse_file(path, source_type)))
    except ParseError as error:
        connection.send(("error", error.code))
    except MemoryError:
        connection.send(("error", limits.ERR_TOO_LARGE))
    except BaseException:
        connection.send(("error", limits.ERR_UNSUPPORTED))
    finally:
        connection.close()


def parse_in_child(path: str, source_type: str, timeout: float | None = None, target=_child_main) -> ParsedDocument:
    """Run parse_file() in its own process and kill it if it takes too long.

    A broken or hostile file can hang or crash a parser. In a child process
    that costs one process, not the worker. `target` exists only so tests can
    swap in a slow function.
    """

    wait = parse_timeout(source_type) if timeout is None else timeout

    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=target, args=(sender, path, source_type), daemon=True)
    process.start()
    sender.close()

    try:
        if not receiver.poll(wait):
            raise ParseError(limits.ERR_TIMEOUT)

        try:
            kind, value = receiver.recv()
        except (EOFError, OSError):
            # The child died without answering (a crash)
            raise ParseError(limits.ERR_UNSUPPORTED) from None

        if kind == "ok":
            return value

        raise ParseError(value)

    finally:
        receiver.close()
        if process.is_alive():
            process.kill()
        process.join(5)
