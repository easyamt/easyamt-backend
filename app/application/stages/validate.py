"""Deterministic validation uses original digital data before the OCR merge."""
from dataclasses import replace

from app.domain.deadline_resolver import resolve_deadline
from app.domain.evidence_validator import EvidenceValidator, weakest_verification
from app.domain.entities import Interpretation, PreparedDocument


def validate_interpretation(prepared: PreparedDocument, result: Interpretation, *, receipt_date=None, threshold=90) -> Interpretation:
    validator = EvidenceValidator(prepared, threshold)
    obligations, warnings = [], []
    for candidate in result.obligations:
        local_id = candidate['local_id']
        matches = [validator.verify(item['page'], item['quote']) for item in candidate['evidence']]
        evidence = [dict(item, page=match.page, verification=match.verification,
                         match_score=match.match_score, boxes=list(match.boxes) or None)
                    for item, match in zip(candidate['evidence'], matches)]
        for index, match in enumerate(matches):
            for code in match.warnings:
                warning = {'code': code, 'ref': local_id, 'evidence_index': index}
                if code == 'evidence_page_corrected':
                    warning.update(from_page=candidate['evidence'][index]['page'], to_page=match.page)
                warnings.append(warning)
        if not matches:
            warnings.append({'code': 'missing_evidence', 'ref': local_id})
        deadline = resolve_deadline(candidate['deadline'], receipt_date=receipt_date, letter_date=result.letter_date)
        warnings.extend({'code': code, 'ref': local_id, 'source': 'deadline_resolver'} for code in deadline.warnings)
        obligations.append(dict(candidate, evidence=evidence, verification=weakest_verification(matches),
                                deadline=dict(candidate['deadline'], status=deadline.status,
                                              due_date=deadline.due_date, anchor_date=deadline.anchor_date)))
    return replace(result, obligations=tuple(obligations), validation_warnings=tuple(warnings))
