from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4
import sys

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.exc import IntegrityError

from app.domain.entities import PreparedDocument
from app.infrastructure.persistence.models import DocumentRow, ObligationRow, EvidenceRow, TaskRow, TaskDependencyRow
from app.schemas.llm_output import InterpretationOutput

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'fixtures'))
from phase2_expected import expected, FILES


def payload():
    value=expected(4)
    value['obligations'][1]['deadline']={'kind':'relative','date':None,'amount':2,'unit':'weeks','anchor':'receipt',
        'anchor_text':None,'quote':'innerhalb von zwei Wochen nach Erhalt'}
    value['tasks']=[{'local_id':'t1','title':value['obligations'][0]['action'],'obligation_id':'o1','depends_on':[],'priority':'medium'},
        {'local_id':'t2','title':value['obligations'][1]['action'],'obligation_id':'o2','depends_on':['t1'],'priority':'high'},
        {'local_id':'t3','title':value['obligations'][2]['action'],'obligation_id':'o3','depends_on':[],'priority':'low'}]
    return value


def auth(token):
    return {'Authorization':'Bearer '+token}


def submit(client,token,value=None):
    value=payload() if value is None else value
    calls=[]
    def interpret(*args,**kwargs):
        calls.append(True)
        return InterpretationOutput.model_validate(deepcopy(value)).to_domain()
    pipeline=client.app.state.pipeline
    pipeline.store=client.app.state.database
    pipeline.provider=SimpleNamespace(interpret=interpret)
    data=(Path(__file__).resolve().parents[1]/'test_documents'/FILES[3]).read_bytes()
    response=client.post('/v1/documents/upload',headers=auth(token),files={'file':('synthetic.pdf',data,'application/pdf')})
    assert response.status_code==202,response.text
    return '/v1/documents/'+response.json()['id'],calls


def test_checklist_reads_completion_blocking_and_idempotence(api_client,token_factory):
    client=api_client;token=token_factory();headers=auth(token)
    path,calls=submit(client,token)
    analysis=client.get(path+'/analysis',headers=headers)
    assert analysis.status_code==200,analysis.text
    tasks=analysis.json()['tasks'];first,second,third=tasks
    assert [task['position'] for task in tasks]==[1,2,3]
    assert second['depends_on']==second['blocked_by']==[first['id']] and second['blocked']
    assert first['due_date']=='2026-11-20' and second['due_date'] is None and third['due_date'] is None
    detail=client.get(path,headers=headers).json()
    assert detail['tasks']==tasks and detail['obligations']==analysis.json()['obligations']
    blocked=client.patch('/v1/tasks/'+second['id'],headers=headers,json={'status':'done'})
    assert blocked.status_code==409 and blocked.json()['code']=='task_blocked'
    done=client.patch('/v1/tasks/'+first['id'],headers=headers,json={'status':'done'})
    assert done.status_code==200 and done.json()['completed_at'] and done.json()['status']=='done'
    again=client.patch('/v1/tasks/'+first['id'],headers=headers,json={'status':'done'})
    assert again.json()==done.json()
    unblocked=client.get(path+'/analysis',headers=headers).json()['tasks'][1]
    assert unblocked['blocked'] is False and unblocked['blocked_by']==[]
    assert client.patch('/v1/tasks/'+second['id'],headers=headers,json={'status':'done'}).status_code==200
    denied=client.patch('/v1/tasks/'+first['id'],headers=headers,json={'status':'todo'})
    assert denied.status_code==409 and denied.json()['code']=='task_has_completed_dependents'
    assert client.patch('/v1/tasks/'+second['id'],headers=headers,json={'status':'todo'}).json()['completed_at'] is None
    assert client.patch('/v1/tasks/'+first['id'],headers=headers,json={'status':'todo'}).status_code==200
    assert client.get(path+'/analysis',headers=headers).json()['tasks'][1]['blocked']
    assert len(calls)==1


def test_anchor_rescheduling_resets_propagation_preserves_ids_edges_status_and_evidence(api_client,token_factory):
    client=api_client;token=token_factory();headers=auth(token)
    path,calls=submit(client,token)
    before=client.get(path+'/analysis',headers=headers).json()
    first=before['tasks'][0]
    assert client.patch('/v1/tasks/'+first['id'],headers=headers,json={'status':'done'}).status_code==200
    result=client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-11-01'})
    assert result.status_code==200,result.text
    tasks=result.json()['tasks']
    assert tasks[0]['due_date']==tasks[1]['due_date']=='2026-11-15'
    assert tasks[0]['status']=='done' and tasks[0]['completed_at']
    assert [t['id'] for t in tasks]==[t['id'] for t in before['tasks']]
    assert [t['depends_on'] for t in tasks]==[t['depends_on'] for t in before['tasks']]
    for original,changed in zip(before['obligations'],result.json()['obligations'],strict=True):
        assert original['evidence']==changed['evidence']
    later=client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-12-01'}).json()
    assert later['tasks'][0]['due_date']=='2026-11-20' and later['tasks'][1]['due_date']=='2026-12-15'
    cleared=client.patch(path+'/anchors',headers=headers,json={'receipt_date':None}).json()
    assert cleared['tasks'][0]['due_date']=='2026-11-20' and cleared['tasks'][1]['due_date'] is None
    assert [t['id'] for t in cleared['tasks']]==[t['id'] for t in before['tasks']]
    assert len(calls)==1


@pytest.mark.parametrize('body',[{}, {'status':'invalid'}, {'status':True}, {'status':'done','user_id':str(uuid4())},
    {'status':'todo','title':'New instruction'}, {'status':'done','due_date':'2026-11-08'}, {'is_completed':True}])
def test_patch_only_accepts_documented_status(api_client,token_factory,body):
    response=api_client.patch('/v1/tasks/'+str(uuid4()),headers=auth(token_factory()),json=body)
    assert response.status_code==422 and response.json()['code']=='validation_error'


@pytest.mark.parametrize('authorization',[None,'Basic bad','Bearer invalid'])
def test_patch_requires_valid_jwt(api_client,authorization):
    response=api_client.patch('/v1/tasks/'+str(uuid4()),headers={'Authorization':authorization} if authorization else {},json={'status':'done'})
    assert response.status_code==401


def test_tasks_do_not_disclose_other_users_and_require_completed_document(api_client,token_factory):
    client=api_client;token=token_factory();headers=auth(token)
    path,_=submit(client,token)
    task=client.get(path+'/analysis',headers=headers).json()['tasks'][0]
    foreign=client.patch('/v1/tasks/'+task['id'],headers=auth(token_factory()),json={'status':'done'})
    absent=client.patch('/v1/tasks/'+str(uuid4()),headers=headers,json={'status':'done'})
    assert foreign.status_code==absent.status_code==404 and foreign.json()['detail']==absent.json()['detail']
    assert client.patch('/v1/tasks/not-a-uuid',headers=headers,json={'status':'done'}).status_code==422
    with client.app.state.database.sessions.begin() as session:
        session.execute(update(DocumentRow).where(DocumentRow.id==UUID(path.rsplit('/',1)[1])).values(status='failed'))
    assert client.patch('/v1/tasks/'+task['id'],headers=headers,json={'status':'done'}).status_code==409


@pytest.mark.parametrize('model',[TaskRow,TaskDependencyRow])
def test_task_or_edge_insert_failure_rolls_back_all_results(api_client,token_factory,model):
    attempted=[]
    def reject(*args):
        attempted.append(True)
        raise IntegrityError('private SQL',{},Exception('private document'))
    event.listen(model,'before_insert',reject)
    try:
        path,_=submit(api_client,token_factory())
    finally:
        event.remove(model,'before_insert',reject)
    with api_client.app.state.database.sessions() as session:
        document=session.get(DocumentRow,UUID(path.rsplit('/',1)[1]))
        assert document.status=='failed' and document.error_code=='persist_failed' and document.summary is None
        for row in (ObligationRow,EvidenceRow,TaskRow,TaskDependencyRow):
            assert session.scalar(select(func.count()).select_from(row))==0
    assert attempted


def test_task_state_and_anchor_failures_roll_back(api_client,token_factory):
    token=token_factory();headers=auth(token)
    path,_=submit(api_client,token)
    before=api_client.get(path+'/analysis',headers=headers).json()
    attempted=[]
    def reject(*args):
        attempted.append(True)
        raise IntegrityError('private SQL',{},Exception('private document'))
    event.listen(TaskRow,'before_update',reject)
    try:
        failed=api_client.patch('/v1/tasks/'+before['tasks'][0]['id'],headers=headers,json={'status':'done'})
        assert failed.status_code==503
        assert api_client.get(path+'/analysis',headers=headers).json()==before
        failed=api_client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-11-01'})
        assert failed.status_code==503
    finally:
        event.remove(TaskRow,'before_update',reject)
    assert len(attempted)==2 and api_client.get(path+'/analysis',headers=headers).json()==before


def test_repeated_completion_and_deletion_do_not_leave_or_duplicate_tasks(api_client,token_factory):
    owner=uuid4();token=token_factory(owner);headers=auth(token)
    path,calls=submit(api_client,token)
    document_id=UUID(path.rsplit('/',1)[1])
    with api_client.app.state.database.documents() as repo:
        assert repo.complete(owner,document_id,PreparedDocument(()),None) is False
    pipeline=api_client.app.state.pipeline
    assert pipeline.slots.acquire(False)
    pipeline.run(owner,document_id,b'ignored duplicate')
    assert len(calls)==1 and len(api_client.get(path+'/analysis',headers=headers).json()['tasks'])==3
    assert api_client.delete(path,headers=headers).status_code==204
    with api_client.app.state.database.sessions() as session:
        for row in (TaskRow,TaskDependencyRow):
            assert session.scalar(select(func.count()).select_from(row))==0


def test_task_openapi_is_authenticated_and_explicit(api_client):
    spec=api_client.get('/openapi.json').json()
    operation=spec['paths']['/v1/tasks/{task_id}']['patch']
    assert operation['security']==[{'HTTPBearer':[]}]
    assert {'200','401','404','409','422','503'}<=set(operation['responses'])
    assert spec['components']['schemas']['TaskUpdate']['additionalProperties'] is False
    assert spec['components']['schemas']['TaskUpdate']['properties']['status']['enum']==['todo','done']


def test_document_progress_maps_planning_and_completed_without_changing_state(api_client,token_factory):
    api_client.app.state.pipeline.store=api_client.app.state.database
    token=token_factory();headers=auth(token)
    created=api_client.post('/v1/documents',headers=headers,json={'file_sha256':'f'*64}).json()
    assert created['progress']==0
    document=UUID(created['id'])
    for stage,progress in [('inspecting',10),('extracting',25),('interpreting',70),('validating',85),('planning',92),('persisting',97)]:
        with api_client.app.state.database.sessions.begin() as session:
            session.execute(update(DocumentRow).where(DocumentRow.id==document).values(status='processing',current_stage=stage))
        status=api_client.get('/v1/documents/'+created['id']+'/status',headers=headers).json()
        assert status['stage']==stage and status['progress']==progress and status['status']=='processing'
    with api_client.app.state.database.sessions.begin() as session:
        session.execute(update(DocumentRow).where(DocumentRow.id==document).values(status='failed',current_stage=None))
    assert api_client.get('/v1/documents/'+created['id']+'/status',headers=headers).json()['progress']==0
    path,_=submit(api_client,token)
    assert api_client.get(path+'/status',headers=headers).json()['progress']==100


def test_legacy_cyclic_dependencies_cannot_silently_change_during_anchor_update(api_client,token_factory):
    token=token_factory();headers=auth(token)
    path,_=submit(api_client,token)
    before=api_client.get(path+'/analysis',headers=headers).json()
    first,second=before['tasks'][:2]
    with api_client.app.state.database.sessions.begin() as session:
        original=session.scalar(select(TaskRow).where(TaskRow.id==UUID(first['id'])))
        session.add(TaskDependencyRow(task_id=original.id,depends_on_task_id=UUID(second['id']),
            user_id=original.user_id,document_id=original.document_id))
    response=api_client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-11-01'})
    assert response.status_code==409 and response.json()['code']=='task_graph_invalid'
    assert api_client.get(path,headers=headers).json()['receipt_date'] is None
    with api_client.app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(TaskDependencyRow))==2


@pytest.mark.parametrize('value', [[], expected(1)])
def test_empty_or_legacy_candidates_generate_only_backed_fallback(api_client,token_factory,value):
    token=token_factory();value=expected(1) if isinstance(value,list) else value
    if isinstance(value,dict):
        value=deepcopy(value)
    path,_=submit(api_client,token,value)
    body=api_client.get(path+'/analysis',headers=auth(token)).json()
    assert len(body['tasks'])==1 and body['tasks'][0]['depends_on']==[]
    assert body['tasks'][0]['title']==body['obligations'][0]['action']


@pytest.mark.parametrize('number',range(1,6))
def test_five_pdf_task_proposals_survive_full_pipeline(api_client,token_factory,number):
    from phase4_expected import with_tasks
    value=with_tasks(number)
    calls=[]
    def interpret(*args,**kwargs):
        calls.append(True)
        return InterpretationOutput.model_validate(value).to_domain()
    pipeline=api_client.app.state.pipeline;pipeline.store=api_client.app.state.database
    pipeline.provider=SimpleNamespace(interpret=interpret)
    token=token_factory();headers=auth(token)
    data=(Path(__file__).resolve().parents[1]/'test_documents'/FILES[number-1]).read_bytes()
    uploaded=api_client.post('/v1/documents/upload',headers=headers,files={'file':('synthetic.pdf',data,'application/pdf')})
    assert uploaded.status_code==202
    result=api_client.get('/v1/documents/'+uploaded.json()['id']+'/analysis',headers=headers).json()
    assert len(result['tasks'])==len(value['tasks'])
    obligations={item['id']:item for item in result['obligations']}
    seen=set()
    for item in result['tasks']:
        assert item['title']==obligations[item['obligation_id']]['action']
        assert set(item['depends_on'])<=seen
        assert item['due_date']==obligations[item['obligation_id']]['deadline']['due_date']
        seen.add(item['id'])
    if number==4:
        assert result['tasks'][1]['depends_on']==[result['tasks'][0]['id']]
    assert len(calls)==1


def test_no_obligations_produces_no_invented_tasks(api_client,token_factory):
    value=expected(1);value['obligations']=[];value['tasks']=[]
    token=token_factory();path,_=submit(api_client,token,value)
    result=api_client.get(path+'/analysis',headers=auth(token)).json()
    assert result['tasks']==[] and result['obligations']==[]
