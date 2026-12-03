"""The only way an uploaded picture is opened.

An image file is hostile until proven otherwise. In order:

1. its first bytes must be PNG, JPEG or WebP (never SVG, which can run script,
   or formats that start other programs, such as EPS);
2. only that one decoder is allowed to open it;
3. the size written in the header is checked before any pixel is decoded, so a
   small file that unpacks to gigabytes (a pixel bomb) costs nothing;
4. animations are refused;
5. the pixels are copied into a new picture. Nothing else survives: no camera
   or place data, no hidden text, no data appended after the picture.

Decoding runs in the parser child (memory limit, timeout, no keys).
"""

import warnings

import limits

# Formats allowed for pictures found inside Word files
EMBEDDED_FORMATS = ("PNG", "JPEG", "GIF", "BMP", "TIFF", "WEBP")


class BadImage(Exception):
    """Not a picture we accept. `too_large` tells a bomb from a broken file."""

    def __init__(self, too_large: bool = False):
        super().__init__("too large" if too_large else "not an accepted picture")
        self.too_large = too_large


def sniff(head: bytes) -> str | None:
    """The format the first bytes announce, or None."""

    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"

    if head.startswith(b"\xff\xd8\xff"):
        return "JPEG"

    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WEBP"

    return None


def _open(path: str):
    """The picture with only its header read, after every check on it."""

    from PIL import Image

    with open(path, "rb") as file:
        kind = sniff(file.read(12))

    if kind is None:
        raise BadImage()

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(path, formats=(kind,))
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise BadImage(too_large=True) from None
    except Exception:
        raise BadImage() from None

    width, height = image.size

    if max(width, height) > limits.MAX_IMAGE_SIDE or width * height > limits.MAX_IMAGE_PIXELS:
        image.close()
        raise BadImage(too_large=True)

    # Phone JPEGs may carry a second small picture: only the first is used
    if width < 1 or height < 1 or (kind != "JPEG" and getattr(image, "is_animated", False)):
        image.close()
        raise BadImage()

    return image


def check(path: str) -> None:
    """Header checks only. Safe to run in the service process."""

    _open(path).close()


def load(path: str):
    """A new RGB picture holding only the pixels of the file."""

    from PIL import Image, ImageOps

    with _open(path) as image:
        try:
            image.load()  # a cut-off or damaged file fails here
            upright = ImageOps.exif_transpose(image)

            if upright.has_transparency_data:
                # Anything "hidden" in see-through pixels is painted over
                layer = upright.convert("RGBA")
                upright = Image.new("RGBA", layer.size, (255, 255, 255, 255))
                upright.alpha_composite(layer)

            clean = upright.convert("RGB")
        except MemoryError:
            raise
        except Exception:
            raise BadImage() from None

    clean.info = {}
    return clean
