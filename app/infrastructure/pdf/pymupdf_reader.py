"""Bounded memory-only PDF inspection/extraction. No local OCR or file storage."""
from contextlib import contextmanager
import math
from threading import Lock

import pymupdf

from app.domain.entities import PageContent, PageInfo, PreparedDocument
from app.domain.errors import UploadRejected


class PyMuPdfReader:
    def __init__(self, *, max_pages=8, min_chars=50, dpi=150, image_threshold=0.2,
                 min_quality=0.85, max_pixels=4000000, max_total_pixels=24000000,
                 max_text=120000, max_image_bytes=16777216):
        self.max_pages, self.min_chars, self.dpi = max_pages, min_chars, dpi
        self.image_threshold, self.min_quality = image_threshold, min_quality
        self.max_pixels, self.max_total_pixels = max_pixels, max_total_pixels
        self.max_text, self.max_image_bytes = max_text, max_image_bytes
        # MuPDF is not generally thread-safe. Serialize native calls in this process.
        self.lock = Lock()
        pymupdf.TOOLS.mupdf_display_errors(False)
        pymupdf.TOOLS.mupdf_display_warnings(False)

    @contextmanager
    def _open(self, data):
        if not data or not data.startswith(b"%PDF-"):
            raise UploadRejected("invalid_file", 415)
        with self.lock:
            document = None
            try:
                document = pymupdf.open(stream=data, filetype="pdf")
                if document.is_encrypted or document.needs_pass or document.metadata.get('encryption'):
                    raise UploadRejected("encrypted_pdf")
                if document.is_repaired or document.page_count < 1:
                    raise UploadRejected("invalid_file", 400)
                if document.page_count > self.max_pages:
                    raise UploadRejected("too_many_pages")
                yield document
            except UploadRejected:
                raise
            except Exception:
                raise UploadRejected("invalid_file", 400) from None
            finally:
                if document is not None:
                    document.close()
                pymupdf.TOOLS.mupdf_warnings(reset=True)

    def _page(self, page):
        rect = page.rect
        if not all(math.isfinite(x) and x > 0 for x in (rect.width, rect.height)):
            raise UploadRejected("invalid_file", 400)
        text = page.get_text("text", sort=True)
        if len(text) > self.max_text:
            raise UploadRejected("document_too_complex")
        chars = [c for c in text if not c.isspace()]
        quality = sum(c.isprintable() and c != '\ufffd' for c in chars) / max(1, len(chars))
        coverage = min(1.0, sum(
            max(0, (pymupdf.Rect(i['bbox']) * page.rotation_matrix & rect).get_area())
            for i in page.get_image_info()
        ) / rect.get_area())
        reasons = []
        if len(chars) < self.min_chars:
            reasons.append("insufficient_digital_text")
        if quality < self.min_quality:
            reasons.append("poor_text_quality")
        if coverage >= self.image_threshold:
            reasons.append("significant_raster_content")
        visual = bool(reasons)
        source = "mixed" if visual and chars else "ocr" if visual else "digital"
        info = PageInfo(page.number + 1, rect.width, rect.height, len(chars), coverage, visual, source, tuple(reasons))
        return info, text

    def inspect(self, data: bytes) -> tuple[PageInfo, ...]:
        with self._open(data) as document:
            pages = tuple(self._page(page)[0] for page in document)
            if sum(p.digital_chars for p in pages) > self.max_text:
                raise UploadRejected("document_too_complex")
            return pages

    def extract(self, data: bytes) -> PreparedDocument:
        pages = []
        total_pixels = total_text = image_bytes = 0
        with self._open(data) as document:
            for page in document:
                info, text = self._page(page)
                total_text += len(text)
                if total_text > self.max_text:
                    raise UploadRejected("document_too_complex")
                rect = page.rect

                def box(coords):
                    rotated = pymupdf.Rect(coords) * page.rotation_matrix
                    return tuple(max(0.0, min(1.0, v)) for v in (
                        (rotated.x0 - rect.x0) / rect.width, (rotated.y0 - rect.y0) / rect.height,
                        (rotated.x1 - rect.x0) / rect.width, (rotated.y1 - rect.y0) / rect.height,
                    ))

                blocks = tuple({'box': box(b[:4]), 'text': b[4], 'order': i}
                               for i, b in enumerate(page.get_text('blocks', sort=True)) if b[6] == 0)
                words = tuple({'box': box(w[:4]), 'text': w[4], 'block': w[5], 'line': w[6], 'word': w[7]}
                              for w in page.get_text('words', sort=True))
                png = None
                if info.needs_visual:
                    scale = min(self.dpi / 72, math.sqrt(self.max_pixels / (rect.width * rect.height)))
                    expected_pixels = math.ceil(rect.width * scale) * math.ceil(rect.height * scale)
                    total_pixels += expected_pixels
                    if total_pixels > self.max_total_pixels:
                        raise UploadRejected("document_too_complex")
                    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
                    png = pixmap.tobytes('png')
                    del pixmap
                    image_bytes += len(png)
                    if image_bytes > self.max_image_bytes:
                        raise UploadRejected("document_too_complex")
                pages.append(PageContent(info, text, blocks, words, png))
        return PreparedDocument(tuple(pages))
