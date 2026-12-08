"""Read the first page of a reference PDF (or image) into positioned elements.

No AI is involved: text, lines, boxes and logos are read straight from the PDF
with pdfplumber. Scanned PDFs and images are read with Tesseract OCR when it is
installed on the server.
"""

from __future__ import annotations

import base64
import io
import re
import statistics

MAX_BYTES = 15 * 1024 * 1024
A4_WIDTH = 595.0


def _color(value) -> str | None:
    """Convert a pdfplumber colour tuple (gray / rgb / cmyk) to CSS."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        value = (value,)
    try:
        value = tuple(float(v) for v in value)
    except (TypeError, ValueError):
        return None
    if len(value) == 1:
        r = g = b = value[0]
    elif len(value) == 3:
        r, g, b = value
    elif len(value) == 4:
        c, m, y, k = value
        r, g, b = (1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)
    else:
        return None
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v * 255))) for v in (r, g, b))


def _phrases_from_words(words: list[dict], dividers: list[tuple] | None = None) -> list[dict]:
    """Group words into lines, then split each line into phrases at large gaps
    or where a vertical line (a table column border) runs between two words."""
    dividers = dividers or []
    words = sorted(words, key=lambda w: (round(w["top"]), w["x0"]))
    lines: list[list[dict]] = []
    for word in words:
        mid = (word["top"] + word["bottom"]) / 2
        for line in lines:
            ref = line[0]
            tolerance = max(2.0, (ref["bottom"] - ref["top"]) * 0.45)
            if abs((ref["top"] + ref["bottom"]) / 2 - mid) <= tolerance:
                line.append(word)
                break
        else:
            lines.append([word])

    phrases = []
    styled_lines = []
    for line in lines:
        # Bold labels and regular values are separate phrases, even when the
        # PDF draws them on top of each other ("Challan No.:" / "DN-0001").
        styles: dict = {}
        for word in line:
            styles.setdefault((bool(word.get("bold")), bool(word.get("italic"))), []).append(word)
        styled_lines.extend(styles.values())
    for line in styled_lines:
        line.sort(key=lambda w: w["x0"])
        current = [line[0]]
        for word in line[1:]:
            size = max(current[-1]["size"], 4)
            prev = current[-1]
            mid = (word["top"] + word["bottom"]) / 2
            crossed = any(
                prev["x1"] - 0.5 <= x <= word["x0"] + 0.5 and top <= mid <= bottom
                for x, top, bottom in dividers
            )
            if crossed or word["x0"] - prev["x1"] > size * 0.9:
                phrases.append(current)
                current = [word]
            else:
                current.append(word)
        phrases.append(current)

    result = []
    for index, group in enumerate(sorted(phrases, key=lambda g: (g[0]["top"], g[0]["x0"]))):
        result.append(
            {
                "id": f"t{index}",
                "text": " ".join(w["text"] for w in group),
                "words": [
                    {"text": w["text"], "x0": round(w["x0"], 2), "x1": round(w["x1"], 2)}
                    for w in group
                ],
                "x0": round(min(w["x0"] for w in group), 2),
                "x1": round(max(w["x1"] for w in group), 2),
                "top": round(min(w["top"] for w in group), 2),
                "bottom": round(max(w["bottom"] for w in group), 2),
                "size": round(statistics.median(w["size"] for w in group), 2),
                "bold": any(w.get("bold") for w in group),
                "italic": any(w.get("italic") for w in group),
                "color": group[0].get("color"),
                "family": group[0].get("family"),
            }
        )
    return result


def _dividers(lines: list[dict], rects: list[dict]) -> list[tuple]:
    out = [
        ((ln["x0"] + ln["x1"]) / 2, ln["top"], ln["bottom"])
        for ln in lines
        if ln["x1"] - ln["x0"] < 2 and ln["bottom"] - ln["top"] > 4
    ]
    for r in rects:
        if r["bottom"] - r["top"] <= 4:
            continue
        if r["x1"] - r["x0"] < 2.5:
            out.append(((r["x0"] + r["x1"]) / 2, r["top"], r["bottom"]))
        elif r["stroke"]:
            out += [(r["x0"], r["top"], r["bottom"]), (r["x1"], r["top"], r["bottom"])]
    return out


def _family(fontname: str) -> str | None:
    name = (fontname or "").lower()
    if any(k in name for k in ("times", "serif", "georgia", "garamond", "cambria", "book")) and "sans" not in name:
        return "'Times New Roman', Times, serif"
    if any(k in name for k in ("courier", "mono", "consol")):
        return "'Courier New', Courier, monospace"
    return None


def _font_flags(fontname: str) -> tuple[bool, bool]:
    name = (fontname or "").lower()
    return (
        any(k in name for k in ("bold", "black", "heavy", "semibold")),
        any(k in name for k in ("italic", "oblique")),
    )


def _glyph_factor(text: str) -> float:
    """Height of the OCR box relative to the font size, from the letters used."""
    tall = any(c.isupper() or c.isdigit() or c in "bdfhklt/|()[]" for c in text)
    low = any(c in "gjpqy,;()[]" for c in text)
    if tall and low:
        return 0.95
    if tall:
        return 0.74
    if low:
        return 0.74
    return 0.55


def _ocr_words(image, scale: float) -> list[dict]:
    try:
        import pytesseract
    except ImportError as exc:
        raise ValueError(
            "This file has no selectable text. Install Tesseract OCR on the server "
            "(apt install tesseract-ocr; pip install pytesseract) or upload a text PDF."
        ) from exc
    try:
        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
    except Exception as exc:  # binary missing or failed
        raise ValueError(
            "OCR failed. Make sure the tesseract-ocr package is installed on the server."
        ) from exc
    words, dividers = [], []
    for i, text in enumerate(data["text"]):
        text = (text or "").strip()
        if not text or float(data["conf"][i]) < 30:
            continue
        x, y, w, h = (data[k][i] * scale for k in ("left", "top", "width", "height"))
        if re.fullmatch(r"[|\[\]_—=-]+", text):
            # table borders are often read as "|" — use them as column dividers
            if "|" in text or "[" in text or "]" in text:
                dividers.append((x + w / 2, y, y + h))
            continue
        if text[0] in "|[" and len(text) > 1:
            dividers.append((x, y, y + h))
            text, x, w = text[1:], x + w / len(text), w - w / len(text)
        if text[-1] in "|]" and len(text) > 1:
            dividers.append((x + w, y, y + h))
            text, w = text[:-1], w - w / len(text)
        words.append(
            {
                "text": text,
                "x0": x,
                "x1": x + w,
                "top": y,
                "bottom": y + h,
                "size": max(5.0, min(h / _glyph_factor(text), 40)),
                "bold": False,
                "italic": False,
                "color": None,
            }
        )
    return words, dividers


def _from_image(data: bytes) -> dict:
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
    except Exception as exc:
        raise ValueError("Attach a PDF, PNG or JPEG file.") from exc
    if image.width * image.height > 40_000_000:
        raise ValueError("The image is too large.")
    return _from_image_object(image, A4_WIDTH, image.height * A4_WIDTH / image.width)


def _image_data_uri(page, bbox) -> str | None:
    try:
        x0, top, x1, bottom = bbox
        x0, top = max(0, x0), max(0, top)
        x1, bottom = min(page.width, x1), min(page.height, bottom)
        if x1 - x0 < 4 or bottom - top < 4:
            return None
        picture = page.crop((x0, top, x1, bottom)).to_image(resolution=150).original
        picture.thumbnail((800, 800))
        output = io.BytesIO()
        picture.convert("RGB").save(output, "PNG", optimize=True)
        return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()
    except Exception:
        return None


def extract_page(data: bytes) -> dict:
    """Return the first page of the reference as positioned elements (units: pt)."""
    if not data:
        raise ValueError("The attached file is empty.")
    if len(data) > MAX_BYTES:
        raise ValueError("The attached file is larger than 15 MB.")
    if not data.startswith(b"%PDF-"):
        return _from_image(data)

    import pdfplumber

    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception as exc:
        raise ValueError("The PDF is corrupt or password protected.") from exc
    with pdf:
        if not pdf.pages:
            raise ValueError("The PDF has no pages.")
        page = pdf.pages[0]
        try:
            # tolerance relative to the font size, so small text is not broken into letters
            raw_words = page.extract_words(
                x_tolerance_ratio=0.22, y_tolerance=2, keep_blank_chars=False, extra_attrs=["fontname", "size"]
            )
        except TypeError:  # pdfplumber < 0.11
            raw_words = page.extract_words(
                x_tolerance=2, y_tolerance=2, keep_blank_chars=False, extra_attrs=["fontname", "size"]
            )
        words = []
        colors = {}
        for char in page.chars:
            colors.setdefault((round(char["x0"]), round(char["top"])), char.get("non_stroking_color"))
        for w in raw_words:
            bold, italic = _font_flags(w.get("fontname", ""))
            words.append(
                {
                    **w,
                    "family": _family(w.get("fontname", "")),
                    "bold": bold,
                    "italic": italic,
                    "color": _color(colors.get((round(w["x0"]), round(w["top"])))),
                }
            )

        if not words:
            image = page.to_image(resolution=200).original
            result = _from_image_object(image, page.width, page.height)
            return result

        rects = []
        for r in page.rects:
            fill = _color(r.get("non_stroking_color")) if r.get("fill") else None
            stroke = _color(r.get("stroking_color")) if r.get("stroke") else None
            if fill in ("#ffffff",) and not stroke:
                continue
            if not fill and not stroke:
                continue
            rects.append(
                {
                    "x0": round(r["x0"], 2),
                    "x1": round(r["x1"], 2),
                    "top": round(r["top"], 2),
                    "bottom": round(r["bottom"], 2),
                    "fill": fill,
                    "stroke": stroke or ("#000000" if r.get("stroke") else None),
                    "width": round(max(0.5, float(r.get("linewidth") or 0.5)), 2),
                }
            )
        lines = []
        for ln in page.lines:
            lines.append(
                {
                    "x0": round(ln["x0"], 2),
                    "x1": round(ln["x1"], 2),
                    "top": round(ln["top"], 2),
                    "bottom": round(ln["bottom"], 2),
                    "color": _color(ln.get("stroking_color")) or "#000000",
                    "width": round(max(0.5, float(ln.get("linewidth") or 0.5)), 2),
                }
            )
        images = []
        for im in page.images[:10]:
            uri = _image_data_uri(page, (im["x0"], im["top"], im["x1"], im["bottom"]))
            if uri:
                images.append(
                    {
                        "x0": round(im["x0"], 2),
                        "x1": round(im["x1"], 2),
                        "top": round(im["top"], 2),
                        "bottom": round(im["bottom"], 2),
                        "src": uri,
                    }
                )
        return {
            "width": round(float(page.width), 2),
            "height": round(float(page.height), 2),
            "texts": _phrases_from_words(words, _dividers(lines, rects)),
            "rects": rects,
            "lines": lines,
            "images": images,
            "ocr": False,
        }


def _scan_lines(image, scale: float) -> list[dict]:
    """Find long straight dark lines (table borders) in a scanned page."""
    try:
        import numpy as np
    except ImportError:
        return []
    dark = np.asarray(image.convert("L")) < 110
    h, w = dark.shape
    found = []

    def runs(mask_1d, min_len):
        padded = np.concatenate(([0], mask_1d.astype(np.int8), [0]))
        diff = np.diff(padded)
        starts, ends = np.where(diff == 1)[0], np.where(diff == -1)[0]
        return [(a, b) for a, b in zip(starts, ends) if b - a >= min_len]

    for axis, length, min_len in ((0, h, w * 0.12), (1, w, h * 0.05)):
        open_segments, segments = {}, []
        for i in range(length):
            line = dark[i, :] if axis == 0 else dark[:, i]
            for a, b in runs(line, min_len):
                key = (int(a) // 6, int(b) // 6)
                if key in open_segments and i - open_segments[key][1] <= 1:
                    open_segments[key][1] = i
                else:
                    open_segments[key] = [i, i, int(a), int(b)]
                    segments.append(open_segments[key])
        for first, last, a, b in segments:
            if last - first > 8:  # a filled area, not a line
                continue
            mid = (first + last + 1) / 2 * scale
            thick = max(0.5, (last - first + 1) * scale)
            if axis == 0:
                found.append({"x0": a * scale, "x1": b * scale, "top": mid, "bottom": mid,
                              "color": "#000000", "width": round(thick, 2)})
            else:
                found.append({"x0": mid, "x1": mid, "top": a * scale, "bottom": b * scale,
                              "color": "#000000", "width": round(thick, 2)})
    return [
        {k: (round(float(v), 2) if k != "color" else v) for k, v in f.items()} for f in found[:400]
    ]


def _even_out_sizes(words: list[dict]) -> None:
    """OCR boxes vary a lot; give every word on a text line the same, smallest size."""
    rows: list[list[dict]] = []
    for word in sorted(words, key=lambda w: w["top"]):
        mid = (word["top"] + word["bottom"]) / 2
        for row in rows:
            if abs((row[0]["top"] + row[0]["bottom"]) / 2 - mid) < 4:
                row.append(word)
                break
        else:
            rows.append([word])
    for row in rows:
        sizes = sorted(w["size"] for w in row if len(w["text"]) > 1) or [w["size"] for w in row]
        size = sizes[0] if len(sizes) < 3 else sizes[len(sizes) // 3]
        for word in row:
            word["size"] = round(size, 2)


def _from_image_object(image, width: float, height: float) -> dict:
    scale = width / image.width
    lines = _scan_lines(image, scale)
    words, dividers = _ocr_words(image, scale)
    dividers += _dividers(lines, [])
    _even_out_sizes(words)
    if not words:
        raise ValueError("No text could be read from the scanned file.")
    return {
        "width": round(float(width), 2),
        "height": round(float(height), 2),
        "texts": _phrases_from_words(words, dividers),
        "rects": [],
        "lines": lines,
        "images": [],
        "ocr": True,
    }
