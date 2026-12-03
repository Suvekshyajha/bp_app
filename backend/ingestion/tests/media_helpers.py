"""Small PDF and DOCX files with pictures in them, for the OCR and caption tests."""

import io
import zlib

from PIL import Image


def picture(width=200, height=150, shade=128):
    return Image.new("RGB", (width, height), (shade, shade, shade))


def png_bytes(image):
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def pdf_with_pictures(pages):
    """`pages` is a list of (text lines, images). Returns the bytes of a PDF."""

    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    page_ids = []

    def add(body):
        number = max(max(objects), 3) + 1
        objects[number] = body
        return number

    def stream(head, data):
        return b"<< %s /Length %d >>\nstream\n" % (head, len(data)) + data + b"\nendstream"

    for lines, images in pages:
        names = []
        content = "BT /F1 12 Tf 72 720 Td 14 TL\n" + "".join(f"({line}) Tj T*\n" for line in lines) + "ET\n"

        for number, image in enumerate(images):
            image = image.convert("RGB")
            head = (
                b"/Type /XObject /Subtype /Image /Width %d /Height %d "
                b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode" % image.size
            )
            names.append(f"/Im{number} {add(stream(head, zlib.compress(image.tobytes())))} 0 R")
            content += f"q 200 0 0 150 72 {400 - 160 * number} cm /Im{number} Do Q\n"

        content_id = add(stream(b"", content.encode()))
        resources = f"<< /Font << /F1 3 0 R >> /XObject << {' '.join(names)} >> >>"
        page_ids.append(add(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources {resources} >>".encode()
        ))

    kids = " ".join(f"{page} 0 R" for page in page_ids)
    objects[2] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()

    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"

    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for number in sorted(objects):
        out += b"%010d 00000 n \n" % offsets[number]
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def docx_with_pictures(parts):
    """`parts` is a list of strings (paragraphs) and PIL images, in order."""

    from docx import Document

    document = Document()
    for part in parts:
        if isinstance(part, str):
            document.add_paragraph(part)
        else:
            document.add_picture(io.BytesIO(png_bytes(part)))
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
