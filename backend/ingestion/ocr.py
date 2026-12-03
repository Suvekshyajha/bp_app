"""Read the text of a scanned page with RapidOCR (runs on this machine).

The engine is loaded on first use, so only a parser child that meets a scanned
page pays for it. Its models are English and Chinese: other scripts, including
Devanagari, are not read.
"""

import functools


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
    """The text of one page picture (a PIL image), one line per found line."""

    import numpy

    result = load()(numpy.array(image.convert("RGB")))
    return "\n".join(result.txts or [])
