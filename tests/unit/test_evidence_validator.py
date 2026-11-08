from dataclasses import replace
import re

import pytest

from app.domain.entities import PageContent, PageInfo, PreparedDocument
from app.domain.evidence_validator import EvidenceValidator, weakest_verification
from app.domain.text_normalization import normalize


def page(text, number=1, visual=False):
    words = []
    for line, value in enumerate(text.splitlines()):
        for index, word in enumerate(value.split()):
            words.append({'text': word, 'box': (.02 + index * .035, .1 + line * .05, .05 + index * .035, .12 + line * .05),
                          'block': 0, 'line': line, 'word': index})
    return PageContent(PageInfo(number, 600, 800, len(text), 1 if visual else 0, visual,
                                'mixed' if text and visual else 'ocr' if visual else 'digital'), text, words=tuple(words))


def verify(text, quote, threshold=90):
    return EvidenceValidator(PreparedDocument((page(text),)), threshold).verify(1, quote)


@pytest.mark.parametrize('source,expected', [
    ('  Bitte\t reichen\nSie ein.  ', 'bitte reichen sie ein.'),
    ('Straße ﬁnden ÄÖÜ a\u0308', 'strasse finden äöü ä'),
    ('\u1100\u1161\u11a8', '각'), ('A\u1ab0', 'a\u1ab0'),
    ('„Nachweis“ – ‚gültig‘', '"nachweis" - \'gültig\''),
    ('Wohnungs-\ngeberbestätigung', 'wohnungsgeberbestätigung'),
    ('Unter\u00ad\nlagen', 'unterlagen'), ('Unter\u00adlagen', 'unterlagen'),
    ('Unter-\n\nlagen', 'unter- lagen'), ('Name—\nBitte', 'name- bitte'),
    ('100-\n200 EUR nicht 23.11.2026', '100- 200 eur nicht 23.11.2026'),
    ('\n\t ', ''), ('', ''), ('A  B', 'a b'),
])
def test_normalization_preserves_meaning_and_offsets(source, expected):
    result = normalize(source)
    assert result.text == expected
    assert len(result.spans) == len(expected)
    assert all(0 <= left < right <= len(source) for left, right in result.spans)


def test_expanded_and_composed_characters_map_to_original_span():
    assert normalize('ß').spans == ((0, 1), (0, 1))
    assert normalize('a\u0308').spans == ((0, 2),)


def test_exact_spacing_german_and_multiline_boxes():
    source = 'Bitte reichen Sie die\nWohnungs-\ngeberbestätigung bis zum 23.11.2026 ein.'
    result = verify(source, 'Bitte  reichen Sie die Wohnungsgeberbestätigung bis zum 23.11.2026 ein.')
    assert result.verification == 'verified' and result.match_score == 100
    assert len(result.boxes) == 3
    assert result.boxes[0]['x0'] == .02 and result.boxes[0]['x1'] > .1
    assert all(0 <= value <= 1 for box in result.boxes for value in box.values())


def test_typographic_quotes_and_fuzzy_typo():
    assert verify('Bitte senden Sie „die Unterlagen“ ein.', 'Bitte senden Sie "die Unterlagen" ein.').verification == 'verified'
    quote = 'Bitte reichen Sie die fehlenden Unterlagen ein.'
    result = verify('Bitte reichen Sie die fehlenden Unterlagem ein.', quote)
    assert result.verification == 'verified' and 90 <= result.match_score < 100
    assert verify('Bitte reichen Sie die fehlenden Unterlagem ein.', quote, 100).verification == 'unverified'


@pytest.mark.parametrize('source,quote', [
    ('Bitte zahlen Sie nicht den Betrag von 100 EUR.', 'Bitte zahlen Sie den Betrag von 100 EUR.'),
    ('Bitte zahlen Sie den Betrag von 200 EUR.', 'Bitte zahlen Sie den Betrag von 100 EUR.'),
    ('Bitte reichen Sie die Unterlagen bis zum 24.11.2026 ein.', 'Bitte reichen Sie die Unterlagen bis zum 23.11.2026 ein.'),
    ('Bitte reichen Sie keine fehlenden Unterlagen ein.', 'Bitte reichen Sie die fehlenden Unterlagen ein.'),
    ('Zahlen Sie den Betrag von 1000 EUR.', 'Zahlen Sie den Betrag von 100 EUR.'),
    ('Bitte reichen Sie Unterlagen ein.', 'Bitte reichen Sie alle notwendigen Unterlagen ein.'),
    ('ABCDEFGHIJKLMNO', 'ABCDEFGHIJKLMNO' * 5),
    ('Bitte zahlen Sie den Betrag von -100 EUR.', 'Bitte zahlen Sie den Betrag von 100 EUR.'),
    ('-100 EUR bis zum 23.11.2026', '100 EUR bis zum 23.11.2026'),
    ('Bitte beachten Sie den Anteil von 100%', 'Bitte beachten Sie den Anteil von 100'),
])
def test_high_similarity_cannot_change_numbers_negations_or_drop_words(source, quote):
    result = verify(source, quote)
    assert result.verification == 'unverified' and not result.boxes


def test_short_absent_and_invalid_page():
    validator = EvidenceValidator(PreparedDocument((page('Bitte reichen Sie die fehlenden Unterlagen ein.'),)))
    assert validator.verify(1, '   kurze  Zitat ').warnings == ('short_quote',)
    assert validator.verify(9, 'Bitte reichen Sie die Unterlagen ein.').warnings == ('evidence_invalid_page',)
    assert validator.verify(1, 'Eine vollständig andere Aussage ohne Beziehung.').verification == 'unverified'


@pytest.mark.parametrize('cited', [1, 3])
def test_adjacent_page_correction(cited):
    quote = 'Bitte reichen Sie die fehlenden Unterlagen ein.'
    prepared = PreparedDocument((page('Andere Inhalte ohne Bezug zur Anforderung.', 1), page(quote, 2), page('', 3)))
    result = EvidenceValidator(prepared).verify(cited, quote)
    assert result.page == 2 and result.verification == 'verified'
    assert result.warnings == ('evidence_page_corrected',)


def test_scan_is_page_only_and_model_text_cannot_verify_it():
    scanned = page('', visual=True)
    scanned = replace(scanned, text='Bitte reichen Sie die fehlenden Unterlagen ein.')
    result = EvidenceValidator(PreparedDocument((scanned,))).verify(1, scanned.text)
    assert result.verification == 'page_only' and not result.boxes and result.match_score is None


def test_mixed_digital_layer_can_verify_but_ocr_words_cannot():
    mixed = page('Bitte reichen Sie die fehlenden Unterlagen ein.', visual=True)
    validator = EvidenceValidator(PreparedDocument((mixed,)))
    assert validator.verify(1, mixed.text).verification == 'verified'
    assert validator.verify(1, 'Die ausschließlich im Bild enthaltene Aussage.').verification == 'page_only'


def test_missing_and_invalid_coordinates_are_not_invented():
    quote = 'Bitte reichen Sie die fehlenden Unterlagen ein.'
    empty = replace(page(quote), words=())
    assert EvidenceValidator(PreparedDocument((empty,))).verify(1, quote).verification == 'unverified'
    broken = page(quote)
    words = list(broken.words)
    words[0] = dict(words[0], box=(-1, .1, .2, .2))
    result = EvidenceValidator(PreparedDocument((replace(broken, words=tuple(words)),))).verify(1, quote)
    assert result.verification == 'unverified' and result.warnings == ('evidence_coordinates_unavailable',)


def test_unusable_word_layer_and_failed_adjacent_candidates():
    invisible = page('\u00ad')
    assert EvidenceValidator(PreparedDocument((invisible,))).verify(1, 'Bitte reichen Sie Unterlagen ein.').verification == 'unverified'
    pages = PreparedDocument(tuple(page('Ein anderer Inhalt ohne die gesuchte Aussage.', n) for n in (1, 2, 3)))
    assert EvidenceValidator(pages).verify(2, 'Bitte reichen Sie Unterlagen ein.').verification == 'unverified'


def test_words_are_not_dehyphenated_across_independent_blocks():
    original=page('Bitte reichen Sie den Nach-\nweis unverzüglich ein.')
    words=tuple(dict(word,block=1) if word['line']==1 else word for word in original.words)
    result=EvidenceValidator(PreparedDocument((replace(original,words=words),))).verify(1,'Bitte reichen Sie den Nachweis unverzüglich ein.')
    assert result.verification=='unverified'


def test_weakest_item_defines_obligation_state():
    from app.domain.evidence_validator import EvidenceResult
    assert weakest_verification([]) == 'unverified'
    assert weakest_verification([EvidenceResult(1, 'verified')]) == 'verified'
    assert weakest_verification([EvidenceResult(1, 'verified'), EvidenceResult(2, 'page_only')]) == 'page_only'
    assert weakest_verification([EvidenceResult(1, 'page_only'), EvidenceResult(2, 'unverified')]) == 'unverified'
