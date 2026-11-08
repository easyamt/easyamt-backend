from pathlib import Path

import pymupdf
import pytest

from app.domain.errors import UploadRejected
from app.infrastructure.pdf.pymupdf_reader import PyMuPdfReader

ROOT = Path(__file__).resolve().parents[1] / 'test_documents'


def pdf(pages=1, *, encrypted=False, width=595, height=842):
    with pymupdf.open() as document:
        for _ in range(pages):
            page = document.new_page(width=width, height=height)
            page.insert_text((40,50), 'Synthetic digital text without personal data. ' * 3)
        return document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw='test-only-owner', user_pw='test-only-user') if encrypted else document.tobytes()


@pytest.mark.parametrize('name,sources', [
    ('01_digital_text_termin.pdf',['digital']), ('02_scan_ocr_only.pdf',['ocr']),
    ('03_hibrido_anexo_ocr.pdf',['digital','ocr']), ('04_tabelle_abhaengigkeiten.pdf',['digital']),
    ('05_mehrdeutig_widersprueche.pdf',['digital']),
])
def test_five_real_fixtures(name, sources):
    data = (ROOT/name).read_bytes()
    reader = PyMuPdfReader()
    inspection = reader.inspect(data)
    result = reader.extract(data)
    assert [p.source for p in inspection] == sources
    assert [p.info.number for p in result.pages] == list(range(1,len(sources)+1))
    for page in result.pages:
        assert bool(page.image_png) == page.info.needs_visual
        if page.image_png:
            assert page.image_png.startswith(b'\x89PNG')
        else:
            assert page.text and page.words and page.blocks
        assert all(0 <= v <= 1 for b in page.blocks for v in b['box'])
        assert all(0 <= v <= 1 for w in page.words for v in w['box'])
    assert 'PDF' not in repr(result)  # Content is excluded from diagnostic repr.


@pytest.mark.parametrize('data,code', [(b'', 'invalid_file'), (b'not a PDF','invalid_file'), (b'%PDF-1.7\ncorrupt','invalid_file')])
def test_invalid_files(data, code):
    with pytest.raises(UploadRejected, match=code):
        PyMuPdfReader().inspect(data)


def test_encrypted_and_page_limit():
    with pytest.raises(UploadRejected, match='encrypted_pdf'):
        PyMuPdfReader().inspect(pdf(encrypted=True))
    with pytest.raises(UploadRejected, match='too_many_pages'):
        PyMuPdfReader(max_pages=1).inspect(pdf(pages=2))


def test_repaired_pdf_is_rejected():
    data=pdf()
    with pytest.raises(UploadRejected, match='invalid_file'):
        PyMuPdfReader().inspect(data[:data.index(b'xref')])


def test_bounds_and_closure():
    data=pdf()
    reader=PyMuPdfReader(max_text=10)
    with pytest.raises(UploadRejected, match='document_too_complex'):
        reader.extract(data)
    assert not reader.lock.locked()
    # A failure must not poison the native lock or subsequent valid reads.
    assert PyMuPdfReader().inspect(data)


def test_mixed_page_and_rotation():
    image=PyMuPdfReader().extract((ROOT/'02_scan_ocr_only.pdf').read_bytes()).pages[0].image_png
    with pymupdf.open() as document:
        page=document.new_page()
        page.insert_text((40,50),'Selectable header ' * 10)
        page.insert_image(pymupdf.Rect(0,100,595,842),stream=image)
        page.set_rotation(90)
        data=document.tobytes()
    result=PyMuPdfReader().extract(data).pages[0]
    assert result.info.source == 'mixed' and result.image_png
    assert result.info.image_coverage > 0.2
    assert all(0 <= v <= 1 for w in result.words for v in w['box'])


def test_blank_page_and_render_budgets():
    with pymupdf.open() as document:
        document.new_page()
        data=document.tobytes()
    assert PyMuPdfReader().extract(data).pages[0].info.needs_visual
    with pytest.raises(UploadRejected, match='document_too_complex'):
        PyMuPdfReader(max_total_pixels=1).extract(data)
    with pytest.raises(UploadRejected, match='document_too_complex'):
        PyMuPdfReader(max_image_bytes=1).extract(data)


def test_unreadable_text_quality_triggers_visual():
    reader=PyMuPdfReader(min_chars=1)
    fake=__import__('types').SimpleNamespace(rect=pymupdf.Rect(0,0,100,100),number=0,
        get_text=lambda *a,**k: '\ufffd'*100, get_image_info=lambda: [])
    info,_=reader._page(fake)
    assert info.needs_visual and 'poor_text_quality' in info.warnings


def test_native_documents_close_on_success_and_failure(monkeypatch):
    data=pdf()
    original=pymupdf.open
    opened=[]
    def tracked(*args,**kwargs):
        document=original(*args,**kwargs);opened.append(document);return document
    monkeypatch.setattr(pymupdf,'open',tracked)
    PyMuPdfReader().extract(data)
    with pytest.raises(UploadRejected):PyMuPdfReader(max_text=1).extract(data)
    assert len(opened)==2 and all(document.is_closed for document in opened)
