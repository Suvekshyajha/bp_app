"""Removes everything but the picture from an uploaded image file, before it is
stored: place and camera data, notes, colour profiles and anything appended.

Only the file's outer structure is read; no pixel is decoded, so this is safe
in the service process and loses no quality. Which way up the camera was held
is the one detail kept.
"""

import struct
import zlib

from image_guard import BadImage, sniff

_PNG_KEPT = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"sBIT", b"pHYs"}
_WEBP_KEPT = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH"}


def _orientation(tiff: bytes) -> int | None:
    """The orientation (2 to 8) written in a block of camera data, or None."""

    order = {b"II": "<", b"MM": ">"}.get(tiff[:2])

    if order is None:
        return None

    try:
        start = struct.unpack_from(order + "I", tiff, 4)[0]

        for index in range(struct.unpack_from(order + "H", tiff, start)[0]):
            entry = start + 2 + 12 * index

            if struct.unpack_from(order + "H", tiff, entry)[0] == 0x0112:
                value = struct.unpack_from(order + "H", tiff, entry + 8)[0]
                return value if 2 <= value <= 8 else None
    except struct.error:
        return None

    return None


def _only_orientation(value: int) -> bytes:
    """Camera data holding one entry."""

    return b"II*\x00" + struct.pack("<IHHHIHHI", 8, 1, 0x0112, 3, 1, value, 0, 0)


def _jpeg(data: bytes) -> bytes:
    out = bytearray()
    turned = None
    position = 2

    while True:
        if position + 2 > len(data) or data[position] != 0xFF:
            raise BadImage()

        marker = data[position + 1]

        if marker == 0xFF:  # padding
            position += 1
            continue

        if marker == 0xD9:  # the end: anything after it is dropped
            break

        length = int.from_bytes(data[position + 2:position + 4], "big")
        end = position + 2 + length

        if length < 2 or end > len(data):
            raise BadImage()

        segment, body = data[position:end], data[position + 4:end]

        if marker == 0xE1 and body.startswith(b"Exif\x00\x00"):
            turned = turned or _orientation(body[6:])
        elif not (0xE0 <= marker <= 0xEF or marker == 0xFE) or (marker == 0xEE and body.startswith(b"Adobe")):
            out += segment  # "Adobe" says how the colours are stored

        position = end

        if marker == 0xDA:  # compressed pixels run up to the next real marker
            while True:
                position = data.find(b"\xff", position)

                if position < 0 or position + 1 >= len(data):
                    raise BadImage()

                following = data[position + 1]

                if following != 0x00 and not 0xD0 <= following <= 0xD7 and following != 0xFF:
                    break

                position += 1 if following == 0xFF else 2

            out += data[end:position]

    head = bytearray(b"\xff\xd8")

    if turned:
        body = b"Exif\x00\x00" + _only_orientation(turned)
        head += b"\xff\xe1" + (len(body) + 2).to_bytes(2, "big") + body

    return bytes(head + out + b"\xff\xd9")


def _png(data: bytes) -> bytes:
    out = bytearray(data[:8])
    position = 8

    while position + 12 <= len(data):
        length = int.from_bytes(data[position:position + 4], "big")
        name = data[position + 4:position + 8]
        end = position + 12 + length

        if end > len(data):
            raise BadImage()

        if name in _PNG_KEPT:
            if zlib.crc32(data[position + 4:end - 4]) != int.from_bytes(data[end - 4:end], "big"):
                raise BadImage()

            out += data[position:end]

        if name == b"IEND":
            return bytes(out)

        position = end

    raise BadImage()


def _webp(data: bytes) -> bytes:
    total = 8 + int.from_bytes(data[4:8], "little")

    if total > len(data):
        raise BadImage()

    chunks: list[tuple[bytes, bytes]] = []
    turned = None
    position = 12

    while position + 8 <= total:
        name = data[position:position + 4]
        length = int.from_bytes(data[position + 4:position + 8], "little")
        body = data[position + 8:position + 8 + length]

        if position + 8 + length > total:
            raise BadImage()

        if name == b"EXIF":
            turned = turned or _orientation(body.removeprefix(b"Exif\x00\x00"))
        elif name in _WEBP_KEPT:
            chunks.append((name, body))

        position += 8 + length + (length % 2)

    if not any(name in (b"VP8 ", b"VP8L") for name, _ in chunks):
        raise BadImage()

    if chunks[0][0] == b"VP8X":
        if len(chunks[0][1]) < 10:
            raise BadImage()

        flags = chunks[0][1][0] & ~0x2C  # no profile, camera data or notes

        if turned:
            flags |= 0x08
            chunks.append((b"EXIF", _only_orientation(turned)))

        chunks[0] = (b"VP8X", bytes([flags]) + chunks[0][1][1:])

    joined = b"".join(
        name + len(body).to_bytes(4, "little") + body + b"\x00" * (len(body) % 2)
        for name, body in chunks
    )

    return b"RIFF" + (len(joined) + 4).to_bytes(4, "little") + b"WEBP" + joined


def strip(data: bytes) -> bytes:
    """The same picture without anything else. Raises BadImage."""

    cleaner = {"JPEG": _jpeg, "PNG": _png, "WEBP": _webp}.get(sniff(data[:12]) or "")

    if cleaner is None:
        raise BadImage()

    return cleaner(data)


def strip_file(path: str) -> int:
    """Rewrites the file without the extras. Returns its new size."""

    with open(path, "rb") as file:
        clean = strip(file.read())

    with open(path, "wb") as file:
        file.write(clean)

    return len(clean)
