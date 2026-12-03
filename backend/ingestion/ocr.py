"""Read the text of a scanned page with RapidOCR (runs on this machine).

The engine is loaded on first use, so only a parser child that meets a scanned
page pays for it. Its models are English and Chinese: other scripts, including
Devanagari, are not read.
"""

import functools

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


def ocr_page(image) -> str:
    """The text of one page picture (a PIL image), one line per found line.
    The rows of a table are written as one line, cells separated by " | "."""

    import numpy

    result = load()(numpy.array(image.convert("RGB")))
    texts = list(result.txts or [])
    boxes = getattr(result, "boxes", None)

    if boxes is None or len(boxes) != len(texts):
        return "\n".join(texts)

    words = [
        (float(min(p[0] for p in box)), float(max(p[0] for p in box)),
         float(min(p[1] for p in box)), float(max(p[1] for p in box)), text)
        for box, text in zip(boxes, texts)
    ]

    return table_layout.page_text(words)
