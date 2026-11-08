"""Explicitly authorized, bounded, billable synthetic PDF quality checks."""
import os
from pathlib import Path
import sys
import time

import pytest

from app.core.settings import Settings
from app.domain.entities import OutputLanguage
from app.infrastructure.llm.gemini_provider import GeminiProvider
from app.infrastructure.pdf.pymupdf_reader import PyMuPdfReader

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'fixtures'))
from phase2_expected import FILES,assert_semantics

pytestmark=pytest.mark.live


@pytest.mark.parametrize('number',range(1,6))
def test_real_vertex_synthetic_pdf(number):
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
