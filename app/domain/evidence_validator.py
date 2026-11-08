"""ADR-005: match independently extracted digital words; never trust model OCR."""
from dataclasses import dataclass
import re

from rapidfuzz import fuzz

from app.domain.entities import PageContent, PreparedDocument
from app.domain.text_normalization import normalize


@dataclass(frozen=True)
class EvidenceResult:
    page: int
    verification: str
    match_score: float | None = None  # SAD/API scale 0..100; SQL adapter stores 0..1.
    boxes: tuple[dict[str, float], ...] = ()
    warnings: tuple[str, ...] = ()


def weakest_verification(items) -> str:
    return max((item.verification for item in items), key={'verified': 0, 'page_only': 1, 'unverified': 2}.__getitem__, default='unverified')


def _word_index(page: PageContent):
    # These are original PDF words, never the model's page_texts. Preserve line
    # breaks for dehyphenation and map normalized characters back to word ranges.
    parts, ranges, position, previous = [], [], 0, None
    for word in page.words:
        line = (word['block'], word['line'])
        separator = '' if previous is None else ' ' if line == previous else '\n' if line[0] == previous[0] else '\n\n'
        parts.append(separator + word['text'])
        position += len(separator)
        ranges.append((position, position + len(word['text'])))
        position += len(word['text'])
        previous = line
    return normalize(''.join(parts)), ranges


def _compatible(quote: str, found: str) -> bool:
    # No partial-token or whole-word insertion/deletion can pass a fuzzy score.
    # Digits/currency and meaning-sensitive words must match verbatim and in order.
    sensitive = r'(?<!\w)[+-]?\s*\d+(?:[.,:/-]\d+)*|[€$£%]|\b(?:eur|euro|usd|gbp|chf|nicht|kein\w*|ohne|nie|niemals|weder|noch|nur|falls|sofern|entfällt|entfallen|zurückgenommen|aufgehoben|widerrufen|statt|muss|müssen|darf|dürfen|kann|können|und|oder)\b'
    if [token.strip() for token in re.findall(sensitive, quote)] != [token.strip() for token in re.findall(sensitive, found)]:
        return False
    first, second = re.findall(r'\w+', quote), re.findall(r'\w+', found)
    return len(first) == len(second) and all(fuzz.ratio(a, b) >= 80 for a, b in zip(first, second))


class EvidenceValidator:
    def __init__(self, prepared: PreparedDocument, threshold: int = 90):
        self.pages = {page.info.number: page for page in prepared.pages}
        self.indices = {number: _word_index(page) for number, page in self.pages.items()}
        self.threshold = threshold

    def _match(self, number, quote):
        page = self.pages[number]
        indexed, ranges = self.indices[number]
        text = indexed.text
        start = text.find(quote)
        score = 100.0
        if start >= 0:
            end = start + len(quote)
        else:
            alignment = fuzz.partial_ratio_alignment(quote, text)
            if alignment is None or not text:
                return None
            score, start, end = alignment.score, alignment.dest_start, alignment.dest_end
            if alignment.src_start != 0 or alignment.src_end != len(quote):
                return EvidenceResult(number, 'unverified', score, warnings=('evidence_partial_match',))
        # Expand to full word boundaries before checking the score or sensitive
        # tokens; otherwise alignment can clip off a changed digit or a negation.
        while start > 0 and text[start - 1].isalnum():
            start -= 1
        if start > 0 and text[start - 1] in '+-' and text[start].isdigit():
            start -= 1
        while end < len(text) and text[end].isalnum():
            end += 1
        if end < len(text) and text[end] in '%€$£':
            end += 1
        found = text[start:end]
        score = min(score, fuzz.ratio(quote, found))
        if not _compatible(quote, found):
            return EvidenceResult(number, 'unverified', score, warnings=('evidence_meaning_mismatch',))
        if score < self.threshold:
            return EvidenceResult(number, 'unverified', score, warnings=('evidence_below_threshold',))
        first, last = indexed.spans[start][0], indexed.spans[end - 1][1]
        selected = [word for word, (left, right) in zip(page.words, ranges) if left < last and right > first]
        lines = {}
        for word in selected:
            key = (word['block'], word['line'])
            x0, y0, x1, y1 = word['box']
            if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                return EvidenceResult(number, 'unverified', score, warnings=('evidence_coordinates_unavailable',))
            box = lines.setdefault(key, {'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1})
            box.update(x0=min(box['x0'], x0), y0=min(box['y0'], y0), x1=max(box['x1'], x1), y1=max(box['y1'], y1))
        return EvidenceResult(number, 'verified', score, tuple(lines.values()))

    def verify(self, page_number: int, quote: str) -> EvidenceResult:
        normalized = normalize(quote).text
        if len(normalized) < 15:
            return EvidenceResult(page_number, 'unverified', warnings=('short_quote',))
        if page_number not in self.pages:
            return EvidenceResult(page_number, 'unverified', warnings=('evidence_invalid_page',))
        if self.pages[page_number].info.source == 'ocr':
            return EvidenceResult(page_number, 'page_only', warnings=('evidence_not_independently_verified',))
        failure = None
        for number in (page_number, page_number - 1, page_number + 1):
            if number not in self.pages or not self.pages[number].words:
                continue
            result = self._match(number, normalized)
            if result is not None and result.verification == 'verified':
                if number != page_number:
                    return EvidenceResult(number, result.verification, result.match_score, result.boxes, ('evidence_page_corrected',))
                return result
            if number == page_number:
                failure = result
        if self.pages[page_number].info.needs_visual:
            return EvidenceResult(page_number, 'page_only', warnings=('evidence_not_independently_verified',))
        return failure or EvidenceResult(page_number, 'unverified', warnings=('evidence_not_found',))
