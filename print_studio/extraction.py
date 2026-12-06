"""Bounded, content-based extraction of untrusted reference files."""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError


@dataclass
class ExtractedPage:
    image: bytes
    text: str
    width: int
    height: int


def _image_bytes(image: Image.Image) -> tuple[bytes, int, int]:
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((2000, 2000))
    output = io.BytesIO()
    image.save(output, "JPEG", quality=85, optimize=True)
    return output.getvalue(), image.width, image.height


def extract_reference(data: bytes, max_bytes: int, max_pages: int) -> list[ExtractedPage]:
    if not data or len(data) > max_bytes:
        raise ValueError("The file is empty or exceeds the upload limit")
    if data.startswith(b"%PDF-"):
        import pypdfium2 as pdfium

        try:
            pdf = pdfium.PdfDocument(data)
            try:
                if not len(pdf) or len(pdf) > max_pages:
                    raise ValueError("The PDF exceeds the page limit or has no pages")
                pages = []
                for index in range(len(pdf)):
                    page = pdf[index]
                    try:
                        page_width, page_height = page.get_size()
                        if (
                            page_width <= 0
                            or page_height <= 0
                            or max(page_width, page_height) > 14400
                        ):
                            raise ValueError("The PDF page dimensions are invalid or too large")
                        text_page = page.get_textpage()
                        try:
                            text = text_page.get_text_range()[:30000]
                        finally:
                            text_page.close()
                        scale = min(1.5, 2000 / max(page_width, page_height))
                        bitmap = page.render(scale=scale)
                        try:
                            image, width, height = _image_bytes(bitmap.to_pil())
                        finally:
                            bitmap.close()
                        pages.append(ExtractedPage(image, text, width, height))
                    finally:
                        page.close()
                return pages
            finally:
                pdf.close()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("The PDF is corrupt, unsupported, or password protected") from exc
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in {"PNG", "JPEG", "WEBP"}:
                raise ValueError("Only PDF, PNG, JPEG and WebP are supported")
            if image.width * image.height > 40_000_000:
                raise ValueError("The image dimensions are too large")
            encoded, width, height = _image_bytes(image)
            return [ExtractedPage(encoded, "", width, height)]
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("The file is not a valid PDF or supported image") from exc
