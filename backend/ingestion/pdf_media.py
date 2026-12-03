"""The pictures of a PDF: OCR for scanned pages, and pictures to caption.

Everything here is optional. A failure skips the page or the picture, never the
document. pypdfium2 is imported only when a PDF actually needs it.
"""

import math
import time
import unicodedata

import limits
import ocr
from doc_model import Block, ParsedDocument
from pictures import Collector


def _ocr_can_read(text: str) -> bool:
    """False when most letters are of a script the OCR models do not know
    (they read English and Chinese), for example Devanagari."""

    letters = [character for character in text if character.isalpha()]
    known = sum(
        any(script in unicodedata.name(character, "") for script in ("LATIN", "CJK"))
        for character in letters
    )
    return not letters or known * 2 >= len(letters)


class PdfMedia:
    def __init__(self, path: str, document: ParsedDocument, captioning: bool):
        self.path = path
        self.document = document
        self.collector = Collector() if captioning else None
        self.ocr_seconds = 0.0
        self._pdf = None
        self._read = 0  # pages given to OCR, counted against the cap
        self._with_text = 0
        self._skipped = 0
        self._pictures_read = 0

    def _page(self, number: int):
        if self._pdf is None:
            import pypdfium2

            self._pdf = pypdfium2.PdfDocument(self.path)

        return self._pdf[number - 1]

    def page(self, number: int, blocks: list[Block], start: int) -> None:
        """Called after page `number` added blocks[start:]."""

        layer = "".join(block.text.strip() for block in blocks[start:])
        # A text layer in another script is kept: OCR would replace it with noise
        scanning = limits.OCR_ENABLED and len(layer) < limits.OCR_MIN_TEXT_CHARS and _ocr_can_read(layer)

        tables = limits.OCR_ENABLED and not scanning and self._pictures_read < limits.MAX_PICTURE_OCR

        if not scanning and not tables and layer and (self.collector is None or self.collector.full):
            return

        try:
            import pypdfium2.raw as raw

            page = self._page(number)
            pictures = list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]))
        except Exception:
            return

        if not pictures:
            return

        found = self._scan(page, number, blocks, start) if scanning else None

        if found == "text":
            return

        # Looked at and nothing to read (a photo, a diagram): remembered, so a
        # file of only such pages can still say what it holds
        if not layer and found != "skipped":
            self.document.picture_pages.append(number)

        # Before any table is added, so captions keep their place
        after = len(blocks)

        if tables and layer:
            self._read_tables(pictures, number, blocks)

        if self.collector is not None:
            self._collect(pictures, number, after)

    def _read_tables(self, pictures: list, number: int, blocks: list[Block]) -> None:
        """A page with text can still show a table as a picture: such pictures
        are read, and only what looks like a table is kept."""

        for picture in pictures:
            if (self._pictures_read >= limits.MAX_PICTURE_OCR
                    or self.ocr_seconds >= limits.OCR_TIME_BUDGET_SECONDS):
                return

            began = time.monotonic()

            try:
                width, height = picture.get_px_size()
                least_width, least_height = limits.MIN_TABLE_PICTURE

                if width < least_width or height < least_height or width * height > limits.MAX_OCR_PIXELS:
                    continue

                self._pictures_read += 1
                text = ocr.ocr_page(picture.get_bitmap().to_pil())
            except Exception:
                continue
            finally:
                self.ocr_seconds += time.monotonic() - began

            rows: list[str] = []

            for line in [*text.split("\n"), ""]:
                if " | " in line:
                    rows.append(line)
                    continue

                if len(rows) >= 2:
                    blocks.append(Block("table", "\n".join(rows), page=number, kind="ocr"))

                rows = []

    def _scan(self, page, number: int, blocks: list[Block], start: int) -> str:
        """OCR one page: "text", "empty", or "skipped" when it was not read."""

        if self._read >= limits.MAX_OCR_PAGES or self.ocr_seconds >= limits.OCR_TIME_BUDGET_SECONDS:
            self._skipped += 1
            return "skipped"

        began = time.monotonic()

        try:
            width, height = page.get_size()  # in points, 72 to the inch
            scale = min(limits.OCR_DPI / 72, math.sqrt(limits.MAX_OCR_PIXELS / (width * height)))
            text = ocr.ocr_page(page.render(scale=scale).to_pil()).strip()
        except Exception:
            self._skipped += 1
            return "skipped"
        finally:
            self.ocr_seconds += time.monotonic() - began

        self._read += 1

        if not text:
            return "empty"

        # The few characters of the text layer are in the picture too
        self._with_text += 1
        blocks[start:] = [Block("paragraph", text, page=number, kind="ocr")]
        return "text"

    def _collect(self, pictures: list, number: int, after: int) -> None:
        for picture in pictures:
            if self.collector.full:
                return

            try:
                if self.collector.wants_size(*picture.get_px_size()):
                    self.collector.add(picture.get_bitmap().to_pil(), number, after)
            except Exception:
                continue

    def finish(self) -> None:
        if self._with_text:
            self.document.notes["ocr_pages"] = self._with_text
        if self._skipped:
            self.document.notes["ocr_skipped_pages"] = self._skipped
        if self.collector is not None:
            self.document.images.extend(self.collector.images)
        if self._pdf is not None:
            self._pdf.close()
