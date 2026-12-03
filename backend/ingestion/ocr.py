"""Read the text of a scanned page with RapidOCR (runs on this machine).

The engine is loaded on first use, so only a parser child that meets a scanned
page pays for it. Its models are English and Chinese: other scripts, including
Devanagari, are not read.
"""

import functools
import math
from statistics import median

import table_layout


@functools.lru_cache(maxsize=1)
def load():
    from rapidocr import ModelType, OCRVersion, RapidOCR

    return RapidOCR(params={
        "Global.log_level": "error",
        "Det.ocr_version": OCRVersion.PPOCRV6,
        "Det.model_type": ModelType.SMALL,
        "Rec.ocr_version": OCRVersion.PPOCRV6,
        "Rec.model_type": ModelType.SMALL,
    })


# Below this average confidence the picture is cleaned up and read again
UNCLEAR_SCORE = 0.8
MAX_ENLARGED_PIXELS = 9_000_000
MAX_TILT_WORDS = 300  # enough to find the angle of a page


def _read(image):
    import numpy

    return load()(numpy.array(image.convert("RGB")))


def _confidence(result) -> float:
    scores = getattr(result, "scores", None)
    return sum(scores) / len(scores) if scores is not None and len(scores) else 0.0


def _sharpened(image):
    """Grey, more contrast, sharper and (if there is room) half as big again."""

    from PIL import ImageFilter, ImageOps

    better = ImageOps.autocontrast(image.convert("L"), cutoff=1).filter(ImageFilter.UnsharpMask(2, 150))
    width, height = better.size
    scale = min(1.5, math.sqrt(MAX_ENLARGED_PIXELS / (width * height)))

    if scale > 1:
        better = better.resize((int(width * scale), int(height * scale)))

    return better


MAX_TILT = 10  # degrees looked for either way
TILT_STEP = 0.25


def _tilt(centres: list, height: float) -> float:
    """The angle (radians) at which the words line up best. Found from where
    the words are: the shape of one small box says little about the page."""

    def lined_up(angle: float) -> float:
        sin, cos = math.sin(-angle), math.cos(-angle)
        ys = sorted(x * sin + y * cos for x, y in centres)
        reach = height / 3
        score = 0.0

        for first, y in enumerate(ys):
            for other in ys[first + 1:]:
                if other - y >= reach:
                    break
                score += 1 - (other - y) / reach

        return score

    steps = int(MAX_TILT / TILT_STEP)
    angles = sorted((math.radians(n * TILT_STEP) for n in range(-steps, steps + 1)), key=abs)
    best = max(angles, key=lined_up)  # of equals, the smallest

    # Only a clear improvement turns the page
    return best if lined_up(best) > lined_up(0.0) * 1.2 + 0.5 else 0.0


def layout(boxes, texts) -> str:
    """The found words as page text. A tilted page is turned level first."""

    if not texts:
        return ""

    centres = [(sum(float(p[0]) for p in box) / 4, sum(float(p[1]) for p in box) / 4) for box in boxes]
    heights = [math.dist(box[0], box[3]) for box in boxes]
    angle = _tilt(centres[:MAX_TILT_WORDS], median(heights))
    cos, sin = math.cos(-angle), math.sin(-angle)
    words = []

    for box, text, (x, y), height in zip(boxes, texts, centres, heights):
        middle_x, middle_y = x * cos - y * sin, x * sin + y * cos
        width = math.dist(box[0], box[1])
        words.append((
            middle_x - width / 2, middle_x + width / 2,
            middle_y - height / 2, middle_y + height / 2, text,
        ))

    return table_layout.page_text(words)


def ocr_page(image) -> str:
    """The text of one page picture (a PIL image), one line per found line.
    The rows of a table are written as one line, cells separated by " | "."""

    result = _read(image)
    texts = list(result.txts or [])

    # An unclear page (blurred, faint) gets a second try; the surer one is kept
    if texts and 0 < _confidence(result) < UNCLEAR_SCORE:
        again = _read(_sharpened(image))

        if _confidence(again) > _confidence(result):
            result, texts = again, list(again.txts or [])

    boxes = getattr(result, "boxes", None)

    if boxes is None or len(boxes) != len(texts):
        return "\n".join(texts)

    return layout(boxes, texts)
