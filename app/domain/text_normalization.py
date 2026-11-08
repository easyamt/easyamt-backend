"""SAD 8.5: conservative Unicode normalization with original-character spans."""
from dataclasses import dataclass
import re
import unicodedata

_TRANSLATION = str.maketrans({**dict.fromkeys('“”„‟«»', '"'), **dict.fromkeys('‘’‚‛', "'"), **dict.fromkeys('–—‐‑−', '-')})


@dataclass(frozen=True)
class NormalizedText:
    text: str
    spans: tuple[tuple[int, int], ...]


def normalize(text: str) -> NormalizedText:
    units = []
    # Keep composing Unicode sequences together, including combining marks outside
    # U+0300..036F and Hangul Jamo. Do not repeatedly normalize long mark runs.
    groups, current, start = [], [], 0
    for position, char in enumerate(text):
        if current and not unicodedata.combining(char):
            previous = unicodedata.normalize('NFKC', ''.join(current))
            if unicodedata.normalize('NFKC', previous + char) == previous + unicodedata.normalize('NFKC', char):
                groups.append((''.join(current), start, position))
                current, start = [], position
        current.append(char)
    if current:
        groups.append((''.join(current), start, len(text)))
    for value, start, end in groups:
        for char in unicodedata.normalize('NFKC', value).casefold():
            char = char.translate(_TRANSLATION)
            units.append((char, start, end))
    raw = ''.join(char for char, _, _ in units)
    removed = set()
    for match in re.finditer(r'(?<=[^\W\d_])[-\u00ad][ \t]*\r?\n[ \t]*(?=[^\W\d_])', raw):
        original = text[units[match.start()][1]:units[match.start()][2]]
        if original not in ('–', '—', '−'):
            removed.update(range(match.start(), match.end()))
    output, spans = [], []
    for index, (char, start, end) in enumerate(units):
        if index in removed or char == '\u00ad':
            continue
        if char.isspace():
            if not output:
                continue
            if output[-1] == ' ':
                spans[-1] = (spans[-1][0], end)
                continue
            char = ' '
        output.append(char)
        spans.append((start, end))
    if output and output[-1] == ' ':
        output.pop()
        spans.pop()
    return NormalizedText(''.join(output), tuple(spans))
