from dataclasses import replace
from datetime import date
from pathlib import Path
import sys

import pytest
import pymupdf

from app.application.stages.interpret import unified_pages
from app.application.stages.validate import validate_interpretation
from app.domain.entities import PreparedDocument
from app.domain.evidence_validator import EvidenceValidator
from app.infrastructure.pdf.pymupdf_reader import PyMuPdfReader
from app.schemas.llm_output import InterpretationOutput

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'fixtures'))
from phase2_expected import FILES, expected


@pytest.mark.parametrize('number', range(1, 6))
def test_original_pdf_candidates_are_verified_and_dates_resolved(number):
    data = (Path(__file__).resolve().parents[1] / 'test_documents' / FILES[number - 1]).read_bytes()
    prepared = PyMuPdfReader().extract(data)
    candidate = InterpretationOutput.model_validate(expected(number)).to_domain()
    validated = validate_interpretation(prepared, candidate, receipt_date=date(2026, 11, 8))
    assert candidate.obligations[0]['evidence'][0].get('verification') is None
    assert all(item['verification'] == ('page_only' if number in (2, 3) else 'verified') for item in validated.obligations)
    for item in validated.obligations:
        if item['deadline']['kind'] == 'absolute':
            assert item['deadline']['due_date'] == date.fromisoformat(item['deadline']['date'])
        for evidence in item['evidence']:
            assert bool(evidence['boxes']) == (evidence['verification'] == 'verified')
    if number == 4:
        assert validated.obligations[2]['deadline']['status'] == 'unresolvable'
        assert any(w['code'] == 'deadline_anchor_unsupported' for w in validated.validation_warnings)
    if number in (2, 3):
        merged = unified_pages(prepared, candidate)
        assert not merged.pages[-1].image_png
        assert validated.obligations[0]['evidence'][0]['verification'] == 'page_only'


def test_absent_evidence_is_weakest_and_does_not_fail_stage():
    candidate = InterpretationOutput.model_validate(expected(1)).to_domain()
    missing = dict(candidate.obligations[0], evidence=[])
    result = validate_interpretation(PreparedDocument(()), replace(candidate, obligations=(missing,)))
    assert result.obligations[0]['verification'] == 'unverified'
    assert {'code': 'missing_evidence', 'ref': 'o1'} in result.validation_warnings


def test_hybrid_obligation_uses_weakest_evidence_and_records_page_correction():
    prepared=PyMuPdfReader().extract((Path(__file__).resolve().parents[1]/'test_documents'/FILES[2]).read_bytes())
    value=expected(3)
    digital='Senden Sie die Unterlagen über das sichere Onlineportal.'
    value['obligations'][0]['evidence'].append({'page':2,'quote':digital})
    candidate=InterpretationOutput.model_validate(value).to_domain()
    # A cited scan stays page_only, even if adjacent text happens to match. To
    # correct a digital citation, use a synthetic second digital page instead.
    validated=validate_interpretation(prepared,candidate)
    assert validated.obligations[0]['verification']=='page_only'
    value['obligations'][0]['evidence'][1]['page']=1
    validated=validate_interpretation(prepared,InterpretationOutput.model_validate(value).to_domain())
    assert [e['verification'] for e in validated.obligations[0]['evidence']]==['page_only','verified']
    from test_evidence_validator import page
    wrong=PreparedDocument((page('Ein anderer digitaler Inhalt auf der ersten Seite.',1),page(digital,2)))
    value['obligations'][0]['evidence']=[{'page':1,'quote':digital}]
    result=validate_interpretation(wrong,InterpretationOutput.model_validate(value).to_domain())
    assert result.validation_warnings==({'code':'evidence_page_corrected','ref':'o1','evidence_index':0,'from_page':1,'to_page':2},)


def test_warnings_keep_local_refs_and_never_adopt_verification_flags():
    candidate = InterpretationOutput.model_validate(expected(4)).to_domain()
    first = dict(candidate.obligations[0], verification='verified', evidence=[{'page': 1, 'quote': 'short'}],
                 deadline={'kind': 'relative', 'amount': 2, 'unit': 'weeks', 'anchor': 'receipt'})
    result = validate_interpretation(PreparedDocument(()), replace(candidate, obligations=(first,)))
    assert result.obligations[0]['verification'] == 'unverified'
    assert result.obligations[0]['deadline']['status'] == 'needs_anchor'
    assert result.validation_warnings == ({'code': 'short_quote', 'ref': 'o1', 'evidence_index': 0},
                                         {'code': 'receipt_date_unknown', 'ref': 'o1', 'source': 'deadline_resolver'})


def test_read_time_overdue_uses_injected_clock_without_rewriting_results():
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from uuid import uuid4
    from app.application.use_cases import DocumentUseCases
    from app.domain.entities import Analysis, OutputLanguage
    repo=MagicMock()
    original={'deadline':{'due_date':date(2026,11,8)}}
    repo.analysis.return_value=Analysis(SimpleNamespace(),(original,))
    user,document=uuid4(),uuid4()
    instant=datetime(2026,11,8,23,30,tzinfo=timezone.utc)
    berlin=DocumentUseCases(repo,OutputLanguage.ENGLISH,app_timezone='Europe/Berlin',now=lambda:instant)
    bogota=DocumentUseCases(repo,OutputLanguage.ENGLISH,app_timezone='America/Bogota',now=lambda:instant)
    assert berlin.analysis(user,document).obligations[0]['deadline']['overdue'] is True
    assert bogota.analysis(user,document).obligations[0]['deadline']['overdue'] is False
    assert 'overdue' not in original['deadline']
    repo.analysis.assert_called_with(user,document)


@pytest.mark.parametrize('kwargs',[{'app_timezone':'Invalid/Timezone'}, {'evidence_fuzzy_threshold':-1}, {'evidence_fuzzy_threshold':101}])
def test_invalid_validation_settings_are_rejected_at_startup(kwargs):
    from pydantic import ValidationError
    from app.core.settings import Settings
    with pytest.raises(ValidationError):
        Settings(_env_file=None,**kwargs)


@pytest.mark.parametrize('rotation', [0, 90, 180, 270])
def test_rotated_pdf_verified_boxes_follow_visible_page_coordinates(rotation):
    text = 'Bitte reichen Sie die fehlenden Unterlagen ein.'
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=800)
        page.insert_text((60, 100), text, fontsize=12)
        page.set_rotation(rotation)
        original = [pymupdf.Rect(w[:4]) * page.rotation_matrix for w in page.get_text('words')]
        expected_box = original[0]
        for rect in original[1:]:
            expected_box |= rect
        visible = page.rect
        target = {'x0': expected_box.x0 / visible.width, 'y0': expected_box.y0 / visible.height,
                  'x1': expected_box.x1 / visible.width, 'y1': expected_box.y1 / visible.height}
        data = doc.tobytes()
    prepared = PyMuPdfReader().extract(data)
    result = EvidenceValidator(prepared).verify(1, text)
    assert result.verification == 'verified' and len(result.boxes) == 1
    assert result.boxes[0] == pytest.approx(target)
