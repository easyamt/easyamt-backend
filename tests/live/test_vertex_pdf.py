"""Explicitly authorized, bounded, billable synthetic PDF quality checks."""
import os
from collections import Counter
from datetime import date
import json
from pathlib import Path
import sys
import time

import pytest

from app.core.settings import Settings
from app.domain.entities import OutputLanguage
from app.infrastructure.llm.gemini_provider import GeminiProvider
from app.infrastructure.pdf.pymupdf_reader import PyMuPdfReader
from app.application.stages.validate import validate_interpretation

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'fixtures'))
from phase2_expected import FILES,assert_semantics

pytestmark=pytest.mark.live


@pytest.mark.parametrize('number',range(1,6))
def test_real_vertex_synthetic_pdf(number, record_property):
    if os.environ.get('EASYAMT_ALLOW_BILLABLE_TESTS')!='1':
        pytest.skip('Requires explicit authorization: EASYAMT_ALLOW_BILLABLE_TESTS=1 and -m live.')
    settings=Settings()
    assert settings.google_cloud_project and settings.gemini_model
    reader=PyMuPdfReader()
    prepared=reader.extract((Path(__file__).resolve().parents[1]/'test_documents'/FILES[number-1]).read_bytes())
    # No transient retries; the sole schema repair allowance remains bounded.
    provider=GeminiProvider(project=settings.google_cloud_project,location=settings.google_cloud_location,
        model=settings.gemini_model,timeout=min(settings.gemini_timeout_seconds,60),retries=0,
        max_output_tokens=min(settings.gemini_max_output_tokens,16000))
    result=provider.interpret(prepared,OutputLanguage.ENGLISH,deadline=time.monotonic()+120)
    assert_semantics(number,result)
    validated=validate_interpretation(prepared,result,receipt_date=date(2026,11,8),
                                     threshold=settings.evidence_fuzzy_threshold)
    evidence=[item for obligation in validated.obligations for item in obligation['evidence']]
    summary={
        'fixture':FILES[number-1], 'model':settings.gemini_model, 'location':settings.google_cloud_location,
        'obligations':len(validated.obligations), 'evidence':dict(Counter(item['verification'] for item in evidence)),
        'deadlines':dict(Counter(item['deadline']['status'] for item in validated.obligations)),
        'warning_codes':sorted({item['code'] for item in validated.validation_warnings}),
    }
    record_property('phase_three_summary',json.dumps(summary,sort_keys=True))
    sources={page.info.number:page.info.source for page in prepared.pages}
    for item in evidence:
        if sources[item['page']]=='ocr':
            assert item['verification']=='page_only' and item['boxes'] is None and item['match_score'] is None
        if item['verification']=='verified':
            assert item['boxes'] and settings.evidence_fuzzy_threshold<=item['match_score']<=100
            assert all(0<=box['x0']<box['x1']<=1 and 0<=box['y0']<box['y1']<=1 for box in item['boxes'])
        else:
            assert item['boxes'] is None
    if number in (1,4,5):
        assert any(item['verification']=='verified' for item in evidence)
        assert all(item['verification']!='page_only' for item in evidence)
    else:
        assert any(item['verification']=='page_only' for item in evidence)
    for item in validated.obligations:
        mention=item['deadline']
        if mention['kind']=='absolute':
            assert mention['status']=='resolved' and mention['due_date']==date.fromisoformat(mention['date'])
        elif mention['kind']=='none':
            assert mention['status']=='none' and mention['due_date'] is None
        elif mention['anchor']=='other' or mention['unit']=='business_days':
            assert mention['status']=='unresolvable' and mention['due_date'] is None
