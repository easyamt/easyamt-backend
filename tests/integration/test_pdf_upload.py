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
    for obligation, candidate in zip(body['obligations'], expected(number)['obligations'], strict=True):
        assert obligation['verification']==('page_only' if number in (2,3) else 'verified')
        assert obligation['deadline']['due_date']==candidate['deadline']['date']
        assert obligation['deadline']['status']==('resolved' if candidate['deadline']['date'] else 'unresolvable')
        for evidence in obligation['evidence']:
            if number in (2,3):
                assert evidence['verification']=='page_only' and evidence['match_score'] is None and evidence['boxes'] is None
            else:
                assert evidence['verification']=='verified' and evidence['match_score']==100 and evidence['boxes']
                assert all(0 <= value <= 1 for box in evidence['boxes'] for value in box.values())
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


def relative_upload(client, token, *, anchor='receipt', unit='weeks', letter_date=None):
    value=expected(1)
    value['letter_date']=letter_date
    value['obligations'][0]['deadline']={'kind':'relative','date':None,'amount':2,'unit':unit,
        'anchor':anchor,'anchor_text':'Synthetic event' if anchor=='other' else None,'quote':'innerhalb von zwei Wochen'}
    calls=[]
    def interpret(*args,**kwargs):
        calls.append(True)
        return InterpretationOutput.model_validate(value).to_domain()
    client.app.state.pipeline.provider=SimpleNamespace(interpret=interpret)
    response=upload(client,token)
    assert response.status_code==202
    return '/v1/documents/'+response.json()['id'],calls


def test_anchors_recompute_transactionally_without_inference_or_evidence_changes(upload_api,token_factory):
    client=upload_api;token=token_factory();headers=auth(token)
    path,calls=relative_upload(client,token)
    original=client.get(path+'/analysis',headers=headers).json()
    assert original['obligations'][0]['deadline']['status']=='needs_anchor'
    evidence=original['obligations'][0]['evidence']
    response=client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-11-08'})
    assert response.status_code==200,response.text
    result=response.json()
    assert result['id']==original['document']['id'] and result['receipt_date']=='2026-11-08'
    assert result['obligations'][0]['deadline']['due_date']=='2026-11-22'
    assert result['obligations'][0]['deadline']['status']=='resolved'
    assert result['obligations'][0]['evidence']==evidence
    assert len(result['tasks'])==1 and result['tasks'][0]['due_date']=='2026-11-22'
    assert result['tasks'][0]['obligation_id']==result['obligations'][0]['id']
    assert not any(w.get('source')=='deadline_resolver' for w in result['warnings'])
    repeat=client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-11-09'})
    assert repeat.json()['obligations'][0]['deadline']['due_date']=='2026-11-23'
    cleared=client.patch(path+'/anchors',headers=headers,json={'receipt_date':None})
    assert cleared.json()['obligations'][0]['deadline']['status']=='needs_anchor'
    assert cleared.json()['obligations'][0]['deadline']['due_date'] is None
    assert cleared.json()['obligations'][0]['evidence']==evidence and len(calls)==1
    after=client.get(path+'/analysis',headers=headers).json()
    assert after['obligations'][0]['deadline']==cleared.json()['obligations'][0]['deadline']


def test_anchors_allow_only_missing_letter_date_and_reject_entire_invalid_change(upload_api,token_factory):
    client=upload_api;token=token_factory();headers=auth(token)
    path,calls=relative_upload(client,token,anchor='letter_date')
    response=client.patch(path+'/anchors',headers=headers,json={'letter_date':'2026-10-20','receipt_date':'2026-11-08'})
    assert response.status_code==200 and response.json()['obligations'][0]['deadline']['due_date']=='2026-11-03'
    identical=client.patch(path+'/anchors',headers=headers,json={'letter_date':'2026-10-20'})
    assert identical.status_code==200
    for value in ('2026-10-21',None):
        denied=client.patch(path+'/anchors',headers=headers,json={'letter_date':value,'receipt_date':'2030-01-01'})
        assert denied.status_code==422 and denied.json()['code']=='validation_error'
        assert client.get(path,headers=headers).json()['receipt_date']=='2026-11-08'
    assert len(calls)==1


@pytest.mark.parametrize('body',[{}, {'receipt_date':'invalid'}, {'receipt_date':'2026-02-30'},
    {'receipt_date':1794096000}, {'receipt_date':'20261108'}, {'receipt_date':'2026-11-08T00:00:00Z'},
    {'user_id':str(uuid4())}, {'due_date':'2026-11-08'}, {'letter_date':True}])
def test_anchor_body_is_restricted_and_date_only(upload_api,token_factory,body):
    response=upload_api.patch('/v1/documents/'+str(uuid4())+'/anchors',headers=auth(token_factory()),json=body)
    assert response.status_code==422 and response.json()['code']=='validation_error'


def test_anchor_authentication_ownership_and_readiness(upload_api,token_factory):
    client=upload_api;token=token_factory();headers=auth(token)
    path,calls=relative_upload(client,token)
    body={'receipt_date':'2026-11-08'}
    assert client.patch(path+'/anchors',json=body).status_code==401
    foreign=client.patch(path+'/anchors',headers=auth(token_factory()),json=body)
    absent=client.patch('/v1/documents/'+str(uuid4())+'/anchors',headers=headers,json=body)
    assert foreign.status_code==absent.status_code==404
    for state in ('queued','processing','failed'):
        with client.app.state.database.sessions.begin() as session:
            session.execute(update(DocumentRow).where(DocumentRow.id==__import__('uuid').UUID(path.rsplit('/',1)[1])).values(status=state))
        response=client.patch(path+'/anchors',headers=headers,json=body)
        assert response.status_code==409 and response.json()['code']=='document_not_ready'
    assert len(calls)==1


def test_anchor_failure_rolls_back_document_and_obligation(upload_api,token_factory):
    from sqlalchemy import event
    from sqlalchemy.exc import IntegrityError
    client=upload_api;token=token_factory();headers=auth(token)
    path,_=relative_upload(client,token)
    before=client.get(path+'/analysis',headers=headers).json()
    attempted=[]
    def fail_update(*args):
        attempted.append(True)
        raise IntegrityError('private SQL',{},Exception('private content'))
    event.listen(ObligationRow,'before_update',fail_update)
    try:
        response=client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-11-08'})
    finally:
        event.remove(ObligationRow,'before_update',fail_update)
    assert attempted and response.status_code==503
    assert client.get(path+'/analysis',headers=headers).json()==before
    assert 'private' not in response.text


def test_anchor_openapi_contract(upload_api):
    spec=upload_api.get('/openapi.json').json()
    operation=spec['paths']['/v1/documents/{document_id}/anchors']['patch']
    assert {'200','401','404','409','422','503'}<=set(operation['responses'])
    body=spec['components']['schemas']['AnchorUpdate']
    assert body['additionalProperties'] is False and set(body['properties'])=={'receipt_date','letter_date'}


def test_receipt_changes_leave_absolute_deadlines_and_evidence_unchanged(upload_api,token_factory):
    client=upload_api;token=token_factory();headers=auth(token)
    response=upload(client,token)
    path='/v1/documents/'+response.json()['id']
    before=client.get(path+'/analysis',headers=headers).json()
    after=client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-01-01'})
    assert after.status_code==200
    assert after.json()['obligations']==before['obligations']


@pytest.mark.parametrize('anchor,unit,code', [('other','days','deadline_anchor_unsupported'),
    ('receipt','business_days','business_days_unsupported')])
def test_unsupported_deadlines_stay_explicit_after_anchor_change(upload_api,token_factory,anchor,unit,code):
    client=upload_api;token=token_factory();headers=auth(token)
    path,calls=relative_upload(client,token,anchor=anchor,unit=unit)
    result=client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-11-08'}).json()
    assert result['obligations'][0]['deadline']['status']=='unresolvable'
    assert result['obligations'][0]['deadline']['due_date'] is None
    assert any(w.get('code')==code for w in result['warnings']) and len(calls)==1
