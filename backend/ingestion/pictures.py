"""Pick the pictures of a document that are worth a caption (runs in the parser
child). Tiny ones (icons), repeats and anything past the cap are left out."""

import hashlib
import io

import limits
from doc_model import PendingImage


class Collector:
    def __init__(self):
        self.images: list[PendingImage] = []
        self._seen: set[bytes] = set()

    @property
    def full(self) -> bool:
        return len(self.images) >= limits.MAX_IMAGES_PER_DOCUMENT

    def wants_size(self, width: int, height: int) -> bool:
        """Checked before a picture is decoded: too small, or too big to open."""

        return limits.MIN_IMAGE_PIXELS <= width * height <= limits.MAX_IMAGE_PIXELS

    def add(self, image, page: int | None, after: int) -> None:
        """`image` is a PIL image; `after` is how many blocks come before it."""

        image = image.convert("RGB")
        digest = hashlib.sha256(image.tobytes()).digest()

        if self.full or digest in self._seen:
            return

        self._seen.add(digest)
        image.thumbnail((limits.CAPTION_IMAGE_SIDE, limits.CAPTION_IMAGE_SIDE))
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=85)
        self.images.append(PendingImage(buffer.getvalue(), page, after))
