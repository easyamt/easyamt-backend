"""Page-preserving recognition merge, with no evidence verification or normalization."""
from dataclasses import replace

from app.domain.entities import Interpretation, PreparedDocument


def unified_pages(prepared: PreparedDocument, result: Interpretation) -> PreparedDocument:
    recognized = {page['page']: page['text'] for page in result.page_texts}
    # Visual transcription replaces incomplete digital text; never concatenate twice.
    # Existing word/block boxes refer only to the original digital layer, not OCR words.
    return PreparedDocument(tuple(
        replace(page, text=recognized[page.info.number], image_png=None) if page.info.needs_visual else page
        for page in prepared.pages
    ))
