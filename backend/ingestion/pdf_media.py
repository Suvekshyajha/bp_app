"""The pictures of a PDF: OCR for scanned pages, and pictures to caption.

Everything here is optional. A failure skips the page or the picture, never the
document. pypdfium2 is imported only when a PDF actually needs it.
"""

import math
import time

import limits
import ocr
from doc_model import Block, ParsedDocument
from pictures import Collector


class PdfMedia:
    def __init__(self, path: str, document: ParsedDocument, captioning: bool):
        self.path = path
        self.document = document
        self.collector = Collector() if captioning else None
        self.ocr_seconds = 0.0
        self._pdf = None
        self._read = 0
        self._skipped = 0

    def _page(self, number: int):
        if self._pdf is None:
            import pypdfium2

            self._pdf = pypdfium2.PdfDocument(self.path)

        return self._pdf[number - 1]

    def page(self, number: int, blocks: list[Block], start: int) -> None:
        """Called after page `number` added blocks[start:]."""

        short = sum(len(block.text.strip()) for block in blocks[start:]) < limits.OCR_MIN_TEXT_CHARS
        scanning = short and limits.OCR_ENABLED

        if not scanning and (self.collector is None or self.collector.full):
            return

        try:
            import pypdfium2.raw as raw

            page = self._page(number)
            pictures = list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]))
        except Exception:
            return

        if not pictures:
            return

        if scanning:
            self._scan(page, number, blocks, start)
        else:
            self._collect(pictures, number, len(blocks))

    def _scan(self, page, number: int, blocks: list[Block], start: int) -> None:
        if self._read >= limits.MAX_OCR_PAGES or self.ocr_seconds >= limits.OCR_TIME_BUDGET_SECONDS:
            self._skipped += 1
            return

        began = time.monotonic()

        try:
            width, height = page.get_size()  # in points, 72 to the inch
            scale = min(limits.OCR_DPI / 72, math.sqrt(limits.MAX_OCR_PIXELS / (width * height)))
            text = ocr.ocr_page(page.render(scale=scale).to_pil()).strip()
        except Exception:
            self._skipped += 1
            return
        finally:
            self.ocr_seconds += time.monotonic() - began

        self._read += 1

        if text:
            # The few characters of the text layer are in the picture too
            blocks[start:] = [Block("paragraph", text, page=number, kind="ocr")]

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
        if self._read:
            self.document.notes["ocr_pages"] = self._read
        if self._skipped:
            self.document.notes["ocr_skipped_pages"] = self._skipped
        if self.collector is not None:
            self.document.images.extend(self.collector.images)
        if self._pdf is not None:
            self._pdf.close()
