"""Split uploads into page images. Originals are never modified."""
from __future__ import annotations

import hashlib
import io

import pymupdf
from PIL import Image, ImageOps

MAX_SIDE = 1600


def _phash(img: Image.Image) -> str:
    """64-bit difference hash: survives re-scans and recompression, used for duplicate pages."""
    g = ImageOps.grayscale(img).resize((9, 8), Image.Resampling.LANCZOS)
    px = list(g.getdata())
    bits = 0
    for r in range(8):
        for c in range(8):
            bits = (bits << 1) | (1 if px[r * 9 + c] > px[r * 9 + c + 1] else 0)
    return f"{bits:016x}"


def _to_png(img: Image.Image) -> tuple[bytes, int, int]:
    img = ImageOps.exif_transpose(img).convert("RGB")
    if max(img.size) > MAX_SIDE:
        img.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue(), img.width, img.height


def render(data: bytes, mime: str, filename: str = "") -> list[dict]:
    pages = []
    if mime == "application/pdf" or filename.lower().endswith(".pdf"):
        doc = pymupdf.open(stream=data, filetype="pdf")
        for i, pg in enumerate(doc):
            pix = pg.get_pixmap(dpi=200)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            out, w, h = _to_png(img)
            pages.append({"page_no": i + 1, "image": out, "width": w, "height": h, "phash": _phash(img),
                          "sha256": hashlib.sha256(out).hexdigest(), "text": pg.get_text()})
    else:
        img = Image.open(io.BytesIO(data))
        out, w, h = _to_png(img)
        pages.append({"page_no": 1, "image": out, "width": w, "height": h, "phash": _phash(img),
                      "sha256": hashlib.sha256(out).hexdigest(), "text": ""})
    return pages


def sniff_mime(data: bytes, filename: str = "") -> str:
    if data[:4] == b"%PDF":
        return "application/pdf"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")
