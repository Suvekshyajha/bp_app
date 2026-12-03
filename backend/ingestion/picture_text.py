"""The words written inside pictures of a document, read with OCR in the parser
child. Everything is optional: a failure skips the picture."""

import hashlib
import time

import limits
import ocr
from doc_model import Block

MIN_PICTURE = (300, 100)  # width, height: smaller holds no readable words
MIN_LETTERS = 12  # fewer is noise (a logo, a stray mark)
LABEL = "Words in a picture: "


def blocks_from(text: str, page: int | None) -> list[Block]:
    """Tables as table blocks, other lines as one paragraph."""

    if sum(character.isalnum() for character in text) < MIN_LETTERS:
        return []

    tables: list[Block] = []
    rows: list[str] = []
    other: list[str] = []

    for line in [*text.split("\n"), ""]:
        if " | " in line:
            rows.append(line)
            continue

        if len(rows) >= 2:
            tables.append(Block("table", "\n".join(rows), page=page, kind="ocr"))
        else:
            other.extend(rows)

        rows = []

        if line.strip():
            other.append(line.strip())

    words = "\n".join(other)

    if sum(character.isalnum() for character in words) < MIN_LETTERS:
        return tables

    return [Block("paragraph", LABEL + words, page=page, kind="ocr"), *tables]


class Reader:
    """Reads at most MAX_PICTURE_OCR different pictures of one document."""

    def __init__(self):
        self.seconds = 0.0
        self._count = 0
        self._seen: set[bytes] = set()

    @property
    def open(self) -> bool:
        return (limits.OCR_ENABLED and self._count < limits.MAX_PICTURE_OCR
                and self.seconds < limits.OCR_TIME_BUDGET_SECONDS)

    def read(self, size: tuple[int, int], load, page: int | None) -> list[Block]:
        """`load` gives the PIL image; it is only called for a big enough one."""

        width, height = size

        if (not self.open or width < MIN_PICTURE[0] or height < MIN_PICTURE[1]
                or width * height > limits.MAX_OCR_PIXELS):
            return []

        began = time.monotonic()

        try:
            image = load()
            digest = hashlib.sha256(image.tobytes()).digest()

            if digest in self._seen:
                return []

            self._seen.add(digest)
            self._count += 1

            return blocks_from(ocr.ocr_page(image), page)
        except Exception:
            return []
        finally:
            self.seconds += time.monotonic() - began
