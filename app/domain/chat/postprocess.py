"""Textual support does not prove authenticity of browser-supplied text."""
import re
from html import unescape

from rapidfuzz import fuzz

from app.domain.chat.entities import ChatAnswer, ChatContext, ChatLanguage, ChatModelReply, Citation
from app.domain.entities import PageContent, PageInfo, PreparedDocument
from app.domain.evidence_validator import EvidenceValidator
from app.domain.text_normalization import normalize

REFUSALS = {
    'es': 'Solo puedo ayudarte con este documento y con los deberes y trámites habituales de las personas que viven en Alemania. ¿Quieres preguntarme algo sobre eso?',
    'en': 'I can only help with this document and with the usual duties and procedures of people living in Germany. Would you like to ask me something about that?',
}
URL = re.compile(r'(?i)\b(?:(?:[a-z][a-z0-9+.-]*://)|www\.|mailto:)[^\s<>"\[\]{}()]+')


def _verbatim(quote: str, source: str, threshold: int) -> str | None:
    # Synthetic geometry only reuses existing matching/token safeguards.
    words = tuple({'text': match[0], 'block': 0, 'line': line_number, 'word': index, 'box': (0.1, 0.1, 0.9, 0.2)}
                  for line_number, line in enumerate(source.splitlines())
                  for index, match in enumerate(re.finditer(r'\S+', line)))
    page = PageContent(PageInfo(1, 1, 1, len(source), 0, False, 'digital'), source, words=words)
    if EvidenceValidator(PreparedDocument((page,)), threshold).verify(1, quote).verification != 'verified':
        return None
    original, candidate = normalize(source), normalize(quote).text
    start = original.text.find(candidate)
    if start >= 0:
        end = start + len(candidate)
    else:
        alignment = fuzz.partial_ratio_alignment(candidate, original.text)
        assert alignment is not None
        start, end = alignment.dest_start, alignment.dest_end
    return source[original.spans[start][0]:original.spans[end - 1][1]]


def postprocess(reply: ChatModelReply, context: ChatContext, language: ChatLanguage,
                threshold: int = 90) -> ChatAnswer:
    if reply.scope == 'out_of_scope':
        return ChatAnswer(reply.scope, REFUSALS[language], (), False, False, ())
    allowed = {match[0].rstrip('.,;:!?') for match in URL.finditer(unescape(context.text))}

    def clean(value: str) -> str:
        return URL.sub(lambda match: match[0] if match[0].rstrip('.,;:!?') in allowed else '', value).strip()

    citations = []
    for citation in reply.citations[:3]:
        for source in context.sources:
            if citation.page is not None and citation.page != source.page:
                continue
            found = _verbatim(citation.quote, source.quote, threshold)
            if found is not None:
                citations.append(Citation(source.page, found))
                break
    followups = tuple(text for item in reply.suggested_followups[:3] if (text := clean(item)[:120]))
    return ChatAnswer(reply.scope, clean(reply.answer)[:3000], tuple(citations), bool(citations),
                      reply.needs_clarification, followups)
