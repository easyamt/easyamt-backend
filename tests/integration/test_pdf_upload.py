from dataclasses import replace
from datetime import datetime,timedelta,timezone
import hashlib
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import sys

import pytest
from sqlalchemy import select,func,update

from app.domain.entities import OutputLanguage
from app.domain.errors import ProcessingError
from app.infrastructure.persistence.models import DocumentRow,ObligationRow,EvidenceRow
from app.schemas.llm_output import InterpretationOutput

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'fixtures'))
from phase2_expected import FILES,expected

ROOT=Path(__file__).resolve().parents[1]/'test_documents'


@pytest.fixture
def upload_api(api_client):
    pipeline=api_client.app.state.pipeline
    pipeline.store=api_client.app.state.database
    def interpret(prepared,language,**kwargs):
        number=getattr(pipeline.provider,'fixture_number',1)
        return InterpretationOutput.model_validate(expected(number),context={
            'page_count':len(prepared.pages),'visual_pages':[p.info.number for p in prepared.pages if p.info.needs_visual],
        }).to_domain()
    pipeline.provider=SimpleNamespace(interpret=interpret,fixture_number=1)
    return api_client


def auth(token):return {'Authorization':'Bearer '+token}


def upload(client,token,data=None,**options):
    return client.post('/v1/documents/upload',headers=auth(token),
        files={'file':('private-name-never-store.pdf',data if data is not None else (ROOT/FILES[0]).read_bytes(),'application/pdf')}, data=options)


@pytest.mark.parametrize('number',range(1,6))
def test_five_pdf_uploads_are_processed_with_mocked_interpretation(upload_api,token_factory,number):
    client=upload_api;client.app.state.pipeline.provider.fixture_number=number
    token=token_factory()
    data=(ROOT/FILES[number-1]).read_bytes()
    response=upload(client,token,data,output_language='de',receipt_date='2026-11-07')
    assert response.status_code==202,response.text
    row=response.json();path='/v1/documents/'+row['id']
    assert row['status']=='queued' and row['file_sha256']==hashlib.sha256(data).hexdigest()
    assert response.headers['location'].endswith(path+'/status')
    status=client.get(path+'/status',headers=auth(token)).json()
    assert status['status']=='completed' and status['stage'] is None and status['analyzed_at']
    result=client.get(path+'/analysis',headers=auth(token))
    assert result.status_code==200,result.text
    body=result.json();assert body['interpretation_verified'] is False
    assert body['document']['page_count']==(2 if number==3 else 1)
    assert body['document']['output_language']=='de'
    assert body['obligations']
    for obligation in body['obligations']:
        assert obligation['verification']=='unverified' and obligation['deadline']['due_date'] is None
        for evidence in obligation['evidence']:
            assert evidence['verification']=='unverified' and evidence['match_score'] is None and evidence['boxes'] is None
    assert 'private-name-never-store' not in result.text
    foreign=auth(token_factory())
    for endpoint in (path,path+'/status',path+'/analysis'):
        assert client.get(endpoint,headers=foreign).status_code==404
    assert client.delete(path,headers=foreign).status_code==404
    assert client.delete(path,headers=auth(token)).status_code==204


def test_upload_requires_auth_before_file_processing(upload_api):
    response=upload_api.post('/v1/documents/upload',content=b'secret body')
    assert response.status_code==401


@pytest.mark.parametrize('options',[{'user_id':str(uuid4())},{'output_language':'fr'},{'receipt_date':'bad-date'}])
def test_invalid_multipart_options(upload_api,token_factory,options):
    assert upload(upload_api,token_factory(),**options).status_code==422


@pytest.mark.parametrize('data,status,code',[(b'',400,'invalid_file'),(b'not pdf',415,'invalid_file'),(b'%PDF-1.7 broken',400,'invalid_file')])
def test_reject_invalid_before_registration(upload_api,token_factory,data,status,code):
    token=token_factory()
    response=upload(upload_api,token,data)
    assert response.status_code==status and response.json()['code']==code
    assert upload_api.get('/v1/documents',headers=auth(token)).json()==[]


def test_size_limit_and_extra_files(upload_api,token_factory):
    client=upload_api;token=token_factory()
    client.app.state.settings.max_upload_bytes=10
    response=upload(client,token,b'x'*11)
    assert response.status_code==413
    response=client.post('/v1/documents/upload',headers=auth(token),content=b'x'*70000)
    assert response.status_code==413
    response=client.post('/v1/documents/upload',headers=auth(token),files=[('file',('a.pdf',b'%PDF-x','application/pdf')),('file',('b.pdf',b'%PDF-y','application/pdf'))])
    assert response.status_code==415


def test_failed_provider_persists_safe_state(upload_api,token_factory):
    client=upload_api;token=token_factory()
    def fail(*a,**k):raise ProcessingError('llm_unavailable')
    client.app.state.pipeline.provider.interpret=fail
    response=upload(client,token);assert response.status_code==202
    path='/v1/documents/'+response.json()['id']
    status=client.get(path+'/status',headers=auth(token)).json()
    assert status['status']=='failed' and status['error_code']=='llm_unavailable'
    assert client.get(path+'/analysis',headers=auth(token)).status_code==409
    with client.app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(ObligationRow))==0
        assert session.scalar(select(func.count()).select_from(EvidenceRow))==0


def test_quota_and_capacity(upload_api,token_factory):
    client=upload_api;token=token_factory()
    pipeline=client.app.state.pipeline
    pipeline.limits=replace(pipeline.limits,per_user_daily=1)
    assert upload(client,token).status_code==202
    assert upload(client,token).status_code==429
    pipeline.limits=replace(pipeline.limits,global_daily=1)
    assert upload(client,token_factory()).status_code==429
    assert pipeline.slots.acquire(False) and pipeline.slots.acquire(False)
    try:assert upload(client,token).status_code==503
    finally:pipeline.slots.release();pipeline.slots.release()


def test_stale_upload_and_metadata_compatibility(upload_api,token_factory):
    client=upload_api;token=token_factory()
    old=client.post('/v1/documents',headers=auth(token),json={'file_sha256':'a'*64}).json()
    assert client.get('/v1/documents/'+old['id']+'/analysis',headers=auth(token)).status_code==409
    with client.app.state.database.sessions.begin() as session:
        session.execute(update(DocumentRow).values(updated_at=datetime.now(timezone.utc)-timedelta(hours=1)))
    assert client.get('/v1/documents/'+old['id']+'/status',headers=auth(token)).json()['status']=='queued'
    with client.app.state.database.sessions.begin() as session:
        session.execute(update(DocumentRow).values(current_stage='interpreting',status='processing'))
    failed=client.get('/v1/documents/'+old['id']+'/status',headers=auth(token)).json()
    assert failed['status']=='failed' and failed['error_code']=='analysis_timeout'


def test_multipart_schema_and_wrong_content_type(upload_api,token_factory):
    response=upload_api.post('/v1/documents/upload',headers=auth(token_factory()),json={'file':'not multipart'})
    assert response.status_code==415
    contract=upload_api.get('/openapi.json').json()['paths']['/v1/documents/upload']['post']
    assert contract['requestBody']['content']['multipart/form-data']['schema']['required']==['file']
    assert '202' in contract['responses']


@pytest.mark.parametrize('kind,code',[('pages','too_many_pages'),('encrypted','encrypted_pdf')])
def test_pdf_limits_reject_before_row_or_model(upload_api,token_factory,kind,code):
    import pymupdf
    with pymupdf.open() as document:
        for _ in range(9 if kind=='pages' else 1):document.new_page()
        data=document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,owner_pw='synthetic-owner',user_pw='synthetic-user') if kind=='encrypted' else document.tobytes()
    token=token_factory()
    response=upload(upload_api,token,data)
    assert response.status_code==422 and response.json()['code']==code
    assert upload_api.get('/v1/documents',headers=auth(token)).json()==[]


def test_upload_never_uses_starlette_disk_spooling(upload_api,token_factory,monkeypatch):
    import starlette.formparsers
    def unexpected_tempfile(*a,**k):raise AssertionError('PDF spooled to disk')
    monkeypatch.setattr(starlette.formparsers,'SpooledTemporaryFile',unexpected_tempfile)
    assert upload(upload_api,token_factory()).status_code==202
