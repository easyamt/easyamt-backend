"""Opt-in real PostgreSQL tests. Never fall back to the application's DATABASE_URL."""
import os
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import IntegrityError
import pytest

from app.core.settings import Settings
from app.infrastructure.persistence.session import Database
from app.main import create_app

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = sorted((ROOT / 'migrations').glob('[0-9][0-9][0-9]_*.sql'))


def apply_migrations(engine):
    assert len(MIGRATIONS) == 3, 'Mount/provide the three baseline SQL files when running PostgreSQL tests.'
    with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
        for path in MIGRATIONS:
            connection.exec_driver_sql(path.read_text(encoding='utf-8'))


@pytest.fixture(scope='module')
def pg_engine():
    value = os.environ.get('INTEGRATION_DATABASE_URL')
    if not value:
        pytest.skip('Set INTEGRATION_DATABASE_URL to a disposable *_test PostgreSQL database.')
    url = make_url(value)
    if url.drivername != 'postgresql+psycopg' or not (url.database or '').endswith('_test'):
        pytest.fail('Integration tests require an explicit postgresql+psycopg URL to a disposable *_test database.')
    engine = create_engine(url, hide_parameters=True)
    with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
        connection.exec_driver_sql((ROOT / 'tests/fixtures/postgres_bootstrap.sql').read_text())
    apply_migrations(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def postgres_client(pg_engine, jwks, monkeypatch):
    connection = pg_engine.connect()
    transaction = connection.begin()
    users = (uuid4(), uuid4())
    connection.execute(text('INSERT INTO auth.users (id) VALUES (:alice), (:bob)'), {'alice': users[0], 'bob': users[1]})
    api = create_app(Settings(_env_file=None, app_env='test', database_url='', supabase_url='https://test-project.supabase.co'))
    db = Database('')
    db.sessions = sessionmaker(bind=connection, expire_on_commit=False, join_transaction_mode='create_savepoint')
    api.state.database = db
    monkeypatch.setattr(api.state.token_verifier.keys, 'fetch_data', lambda: jwks)
    try:
        with TestClient(api) as client:
            yield client, users, connection
    finally:
        transaction.rollback()
        connection.close()


def auth(token):
    return {'Authorization': 'Bearer ' + token}


def test_postgres_crud_and_isolation_under_bypass_role(postgres_client, token_factory):
    client, (alice_id, bob_id), connection = postgres_client
    bypass = connection.execute(text('SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user')).scalar_one()
    assert bypass is True  # Test ownership in the same threat model as runtime SQL.
    alice, bob = token_factory(alice_id), token_factory(bob_id)
    a = client.post('/v1/documents', headers=auth(alice), json={'file_sha256': 'a' * 64, 'output_language': 'de'})
    b = client.post('/v1/documents', headers=auth(bob), json={'file_sha256': 'b' * 64})
    assert a.status_code == b.status_code == 201
    assert a.json()['output_language'] == 'de'
    path = '/v1/documents/' + a.json()['id']
    assert client.get(path, headers=auth(bob)).status_code == 404
    assert client.delete(path, headers=auth(bob)).status_code == 404
    assert client.get('/v1/documents', headers=auth(bob)).json() == [b.json()]
    assert client.get('/v1/documents', headers=auth(alice)).json() == [a.json()]
    assert client.get(path, headers=auth(alice)).json() == a.json()
    assert client.delete(path, headers=auth(alice)).status_code == 204
    assert client.get(path, headers=auth(alice)).status_code == 404
    assert client.get('/v1/documents', headers=auth(bob)).json() == [b.json()]


def test_document_delete_cascades_existing_children(postgres_client, token_factory):
    client, (alice, _), connection = postgres_client
    token = token_factory(alice)
    response = client.post('/v1/documents', headers=auth(token), json={'file_sha256': 'c' * 64})
    document_id = response.json()['id']
    obligation, evidence, first, second = [uuid4() for _ in range(4)]
    params = {'u': alice, 'd': document_id, 'o': obligation, 'e': evidence, 'a': first, 'b': second}
    connection.execute(text("INSERT INTO obligations (id,user_id,document_id,local_key,title) VALUES (:o,:u,:d,'o1','Synthetic obligation')"), params)
    connection.execute(text("INSERT INTO evidence (id,user_id,document_id,obligation_id,quote,page_number,verification_status) VALUES (:e,:u,:d,:o,'Synthetic quote',1,'unverified')"), params)
    connection.execute(text("INSERT INTO tasks (id,user_id,document_id,obligation_id,title) VALUES (:a,:u,:d,:o,'First task'),(:b,:u,:d,:o,'Second task')"), params)
    connection.execute(text('INSERT INTO task_dependencies (task_id,depends_on_task_id,user_id,document_id) VALUES (:b,:a,:u,:d)'), params)
    assert client.delete('/v1/documents/' + document_id, headers=auth(token)).status_code == 204
    for table in ('obligations', 'evidence', 'tasks', 'task_dependencies'):
        assert connection.execute(text(f'SELECT count(*) FROM {table} WHERE document_id = :d'), params).scalar_one() == 0


def test_rls_owner_select_and_no_user_writes(postgres_client):
    _, (alice, bob), connection = postgres_client
    connection.execute(text("INSERT INTO documents(user_id,file_sha256,output_language) VALUES (:a,:hash,'en'),(:b,:hash,'en')"), {'a': alice, 'b': bob, 'hash': 'd' * 64})
    # Match Supabase's existing table grants and prove RLS blocks writes on its own.
    connection.exec_driver_sql('GRANT DELETE ON documents TO authenticated')
    connection.exec_driver_sql('SET LOCAL ROLE authenticated')
    connection.execute(text("SELECT set_config('request.jwt.claim.sub', :user_id, true)"), {'user_id': str(alice)})
    assert connection.execute(text('SELECT user_id FROM documents')).scalars().all() == [alice]
    # DELETE has no policy: even an owner cannot write via the authenticated role.
    assert connection.execute(text('DELETE FROM documents WHERE user_id = :u'), {'u': alice}).rowcount == 0
    connection.exec_driver_sql('RESET ROLE')
    assert connection.execute(text('SELECT count(*) FROM documents WHERE user_id = :u'), {'u': alice}).scalar_one() == 1


def test_baseline_can_be_reapplied_without_data_loss(pg_engine):
    user = uuid4()
    document = uuid4()
    with pg_engine.begin() as connection:
        connection.execute(text('INSERT INTO auth.users (id) VALUES (:u)'), {'u': user})
        connection.execute(text("INSERT INTO documents(id,user_id,file_sha256,output_language) VALUES (:d,:u,:hash,'de')"), {'d': document, 'u': user, 'hash': 'e' * 64})
    try:
        apply_migrations(pg_engine)
        apply_migrations(pg_engine)
        with pg_engine.connect() as connection:
            assert connection.execute(text('SELECT output_language FROM documents WHERE id = :d'), {'d': document}).scalar_one() == 'de'
            assert connection.execute(text("SELECT count(*) FROM pg_policies WHERE schemaname = 'public'")).scalar_one() == 5
    finally:
        with pg_engine.begin() as connection:
            connection.execute(text('DELETE FROM auth.users WHERE id = :u'), {'u': user})


@pytest.mark.parametrize('field,value', [('output_language', 'fr'), ('file_sha256', 'invalid'), ('page_count', 9), ('status', 'invented')])
def test_baseline_document_checks_are_enforced(postgres_client, field, value):
    _, (user, _), connection = postgres_client
    values = {'user_id': user, 'file_sha256': 'f' * 64, 'output_language': 'en', field: value}
    # Field names come only from the constant parameterization above.
    columns = ','.join(values)
    placeholders = ','.join(':' + key for key in values)
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(text(f'INSERT INTO documents ({columns}) VALUES ({placeholders})'), values)


def test_baseline_rejects_cross_owner_children(postgres_client):
    _, (alice, bob), connection = postgres_client
    document = connection.execute(text("INSERT INTO documents(user_id,file_sha256,output_language) VALUES (:u,:hash,'en') RETURNING id"), {'u': alice, 'hash': 'a' * 64}).scalar_one()
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(text("INSERT INTO obligations(document_id,user_id,local_key,title) VALUES (:d,:u,'o1','Synthetic')"), {'d': document, 'u': bob})


@pytest.mark.parametrize('number',range(1,6))
def test_phase_two_upload_persists_candidates_without_tasks(postgres_client,token_factory,number):
    import sys
    from types import SimpleNamespace
    from app.schemas.llm_output import InterpretationOutput
    sys.path.insert(0,str(ROOT/'tests/fixtures'))
    from phase2_expected import FILES,expected,assert_semantics
    client,(alice,bob),connection=postgres_client
    pipeline=client.app.state.pipeline
    pipeline.store=client.app.state.database
    def interpretation(prepared,language,**kwargs):
        result=InterpretationOutput.model_validate(expected(number),context={'page_count':len(prepared.pages),
            'visual_pages':[p.info.number for p in prepared.pages if p.info.needs_visual]}).to_domain()
        assert_semantics(number,result)
        return result
    pipeline.provider=SimpleNamespace(interpret=interpretation)
    token=token_factory(alice)
    data=(ROOT/'tests/test_documents'/FILES[number-1]).read_bytes()
    response=client.post('/v1/documents/upload',headers=auth(token),files={'file':('synthetic.pdf',data,'application/pdf')})
    assert response.status_code==202,response.text
    document_id=response.json()['id'];path='/v1/documents/'+document_id
    status=client.get(path+'/status',headers=auth(token)).json()
    assert status['status']=='completed',status
    body=client.get(path+'/analysis',headers=auth(token)).json()
    assert body['document']['id']==document_id and body['interpretation_verified'] is False
    assert len(body['obligations'])==len(expected(number)['obligations'])
    rows=connection.execute(text('SELECT user_id,verification,due_date,confidence FROM obligations WHERE document_id=:d ORDER BY sort_order'),{'d':document_id}).mappings().all()
    from datetime import date
    state='page_only' if number in (2,3) else 'verified'
    assert len(rows)==len(expected(number)['obligations'])
    for row,candidate in zip(rows,expected(number)['obligations'],strict=True):
        day=candidate['deadline']['date']
        assert row['user_id']==alice and row['verification']==state and row['confidence'] is None
        assert row['due_date']==(date.fromisoformat(day) if day else None)
    evidence=connection.execute(text('SELECT verification_status,bounding_boxes,match_score FROM evidence WHERE document_id=:d'),{'d':document_id}).mappings().all()
    assert evidence
    if state=='page_only':
        assert all(r['verification_status']==state and r['bounding_boxes'] is None and r['match_score'] is None for r in evidence)
    else:
        assert all(r['verification_status']==state and r['bounding_boxes'] and float(r['match_score'])==1 for r in evidence)
    assert connection.execute(text('SELECT count(*) FROM tasks WHERE document_id=:d'),{'d':document_id}).scalar_one()==len(expected(number)['obligations'])
    assert connection.execute(text('SELECT count(*) FROM task_dependencies WHERE document_id=:d'),{'d':document_id}).scalar_one()==0
    for endpoint in (path,path+'/status',path+'/analysis'):
        assert client.get(endpoint,headers=auth(token_factory(bob))).status_code==404
    assert client.delete(path,headers=auth(token)).status_code==204
    assert connection.execute(text('SELECT count(*) FROM obligations WHERE document_id=:d'),{'d':document_id}).scalar_one()==0
    assert connection.execute(text('SELECT count(*) FROM evidence WHERE document_id=:d'),{'d':document_id}).scalar_one()==0


def test_phase_two_partial_persistence_is_rolled_back(postgres_client,token_factory):
    import sys
    from types import SimpleNamespace
    from sqlalchemy import event
    from app.infrastructure.persistence.models import EvidenceRow
    from app.schemas.llm_output import InterpretationOutput
    sys.path.insert(0,str(ROOT/'tests/fixtures'))
    from phase2_expected import FILES,expected
    client,(alice,_),connection=postgres_client
    pipeline=client.app.state.pipeline;pipeline.store=client.app.state.database
    pipeline.provider=SimpleNamespace(interpret=lambda *a,**k:InterpretationOutput.model_validate(expected(1)).to_domain())
    attempted=[]
    def reject_evidence(*args):
        from sqlalchemy.exc import IntegrityError
        attempted.append(True)
        raise IntegrityError('secret SQL',{},Exception('private document'))
    event.listen(EvidenceRow,'before_insert',reject_evidence)
    try:
        response=client.post('/v1/documents/upload',headers=auth(token_factory(alice)),
            files={'file':('synthetic.pdf',(ROOT/'tests/test_documents'/FILES[0]).read_bytes(),'application/pdf')})
    finally:event.remove(EvidenceRow,'before_insert',reject_evidence)
    assert response.status_code==202
    assert attempted  # Prove rollback was tested at the intended child-insert boundary.
    document_id=response.json()['id']
    row=connection.execute(text('SELECT status,error_code,summary FROM documents WHERE id=:d'),{'d':document_id}).mappings().one()
    assert row['status']=='failed' and row['error_code']=='persist_failed' and row['summary'] is None
    for table in ('obligations','evidence'):
        assert connection.execute(text(f'SELECT count(*) FROM {table} WHERE document_id=:d'),{'d':document_id}).scalar_one()==0


def test_phase_two_failed_or_deleted_documents_cannot_be_resurrected(postgres_client):
    from app.infrastructure.persistence.repositories import SqlDocumentRepository
    from app.domain.entities import OutputLanguage,PreparedDocument,ProcessingLimits,PageInfo
    client,(alice,bob),connection=postgres_client
    with client.app.state.database.documents() as repo:
        document=repo.create_upload(alice,file_sha256='a'*64,output_language=OutputLanguage.ENGLISH,receipt_date=None,
            pages=(PageInfo(1,100,100,100,0,False,'digital'),),limits=ProcessingLimits())
        assert repo.claim(bob,document.id) is False
        assert repo.claim(alice,document.id) is True
        assert repo.claim(alice,document.id) is False
        repo.fail(alice,document.id,'analysis_timeout')
        assert repo.set_stage(alice,document.id,'persisting') is False
        assert repo.complete(alice,document.id,PreparedDocument(()),None) is False
        assert repo.delete(alice,document.id)
        assert repo.claim(alice,document.id) is False
        assert repo.complete(alice,document.id,PreparedDocument(()),None) is False


def test_phase_three_anchor_updates_are_scoped_and_preserve_evidence(postgres_client,token_factory):
    import sys
    from types import SimpleNamespace
    from app.schemas.llm_output import InterpretationOutput
    from datetime import date
    sys.path.insert(0,str(ROOT/'tests/fixtures'))
    from phase2_expected import expected,FILES
    client,(alice,bob),connection=postgres_client
    value=expected(1)
    value['obligations'][0]['deadline']={'kind':'relative','date':None,'amount':1,'unit':'months',
        'anchor':'receipt','anchor_text':None,'quote':'innerhalb eines Monats nach Erhalt'}
    pipeline=client.app.state.pipeline;pipeline.store=client.app.state.database
    calls=[]
    def interpret(*a,**k):
        calls.append(True)
        return InterpretationOutput.model_validate(value).to_domain()
    pipeline.provider=SimpleNamespace(interpret=interpret)
    headers=auth(token_factory(alice))
    response=client.post('/v1/documents/upload',headers=headers,
        files={'file':('synthetic.pdf',(ROOT/'tests/test_documents'/FILES[0]).read_bytes(),'application/pdf')})
    assert response.status_code==202
    doc=response.json()['id'];path='/v1/documents/'+doc
    before=client.get(path+'/analysis',headers=headers).json()
    assert before['obligations'][0]['deadline']['status']=='needs_anchor'
    assert client.patch(path+'/anchors',headers=auth(token_factory(bob)),json={'receipt_date':'2026-01-31'}).status_code==404
    updated=client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-01-31'})
    assert updated.status_code==200,updated.text
    assert updated.json()['obligations'][0]['deadline']['due_date']=='2026-02-28'
    assert updated.json()['obligations'][0]['evidence']==before['obligations'][0]['evidence']
    saved=connection.execute(text('SELECT due_date,deadline_anchor_date FROM obligations WHERE document_id=:d AND user_id=:u'),
        {'d':doc,'u':alice}).mappings().one()
    assert saved=={'due_date':date(2026,2,28),'deadline_anchor_date':date(2026,1,31)}
    assert len(calls)==1


def test_phase_three_anchor_sql_failure_rolls_back_prior_document_update(postgres_client,token_factory):
    import sys
    from types import SimpleNamespace
    from sqlalchemy import event
    from app.infrastructure.persistence.models import ObligationRow
    from app.schemas.llm_output import InterpretationOutput
    sys.path.insert(0,str(ROOT/'tests/fixtures'))
    from phase2_expected import expected,FILES
    client,(alice,_),connection=postgres_client
    value=expected(1)
    value['obligations'][0]['deadline']={'kind':'relative','date':None,'amount':7,'unit':'days',
        'anchor':'receipt','anchor_text':None,'quote':'innerhalb von sieben Tagen'}
    pipeline=client.app.state.pipeline;pipeline.store=client.app.state.database
    pipeline.provider=SimpleNamespace(interpret=lambda *a,**k:InterpretationOutput.model_validate(value).to_domain())
    headers=auth(token_factory(alice))
    response=client.post('/v1/documents/upload',headers=headers,
        files={'file':('synthetic.pdf',(ROOT/'tests/test_documents'/FILES[0]).read_bytes(),'application/pdf')})
    assert response.status_code==202
    path='/v1/documents/'+response.json()['id']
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


def test_phase_three_fuzzy_score_is_normalized_in_postgres(postgres_client,token_factory):
    import sys
    from types import SimpleNamespace
    from app.schemas.llm_output import InterpretationOutput
    sys.path.insert(0,str(ROOT/'tests/fixtures'))
    from phase2_expected import expected,FILES
    client,(alice,_),connection=postgres_client
    value=expected(1)
    value['obligations'][0]['evidence'][0]['quote']=value['obligations'][0]['evidence'][0]['quote'].replace('spätestens','spätestenz')
    pipeline=client.app.state.pipeline;pipeline.store=client.app.state.database
    pipeline.provider=SimpleNamespace(interpret=lambda *a,**k:InterpretationOutput.model_validate(value).to_domain())
    headers=auth(token_factory(alice))
    response=client.post('/v1/documents/upload',headers=headers,
        files={'file':('synthetic.pdf',(ROOT/'tests/test_documents'/FILES[0]).read_bytes(),'application/pdf')})
    assert response.status_code==202
    doc=response.json()['id']
    result=client.get('/v1/documents/'+doc+'/analysis',headers=headers)
    assert result.status_code==200
    evidence=result.json()['obligations'][0]['evidence'][0]
    assert evidence['verification']=='verified' and 90 <= evidence['match_score'] < 100 and evidence['boxes']
    stored=connection.execute(text('SELECT match_score FROM evidence WHERE document_id=:d AND user_id=:u'),{'d':doc,'u':alice}).scalar_one()
    assert 0.9 <= float(stored) < 1 and evidence['match_score']==pytest.approx(float(stored)*100)


def phase_four_upload(client,user,token_factory,value=None):
    import sys
    from types import SimpleNamespace
    from app.schemas.llm_output import InterpretationOutput
    sys.path.insert(0,str(ROOT/'tests/fixtures'))
    from phase4_expected import with_tasks
    from phase2_expected import FILES
    value=with_tasks(4) if value is None else value
    value['obligations'][1]['deadline']={'kind':'relative','date':None,'amount':2,'unit':'weeks','anchor':'receipt',
        'anchor_text':None,'quote':'innerhalb von zwei Wochen nach Erhalt'}
    pipeline=client.app.state.pipeline;pipeline.store=client.app.state.database
    calls=[]
    def interpret(*a,**k):
        calls.append(True)
        return InterpretationOutput.model_validate(value).to_domain()
    pipeline.provider=SimpleNamespace(interpret=interpret)
    headers=auth(token_factory(user))
    response=client.post('/v1/documents/upload',headers=headers,
        files={'file':('synthetic.pdf',(ROOT/'tests/test_documents'/FILES[3]).read_bytes(),'application/pdf')})
    assert response.status_code==202
    return '/v1/documents/'+response.json()['id'],headers,calls


def test_phase_four_tasks_and_anchors_are_atomic_scoped_and_idempotent(postgres_client,token_factory):
    from app.domain.entities import PreparedDocument
    from uuid import UUID
    client,(alice,bob),connection=postgres_client
    path,headers,calls=phase_four_upload(client,alice,token_factory)
    before=client.get(path+'/analysis',headers=headers).json()
    tasks=before['tasks'];assert len(tasks)==3
    assert tasks[1]['blocked_by']==[tasks[0]['id']]
    assert client.patch('/v1/tasks/'+tasks[1]['id'],headers=headers,json={'status':'done'}).status_code==409
    assert client.patch('/v1/tasks/'+tasks[0]['id'],headers=auth(token_factory(bob)),json={'status':'done'}).status_code==404
    changed=client.patch('/v1/tasks/'+tasks[0]['id'],headers=headers,json={'status':'done'})
    assert changed.status_code==200
    assert client.patch('/v1/tasks/'+tasks[0]['id'],headers=headers,json={'status':'done'}).json()==changed.json()
    updated=client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-11-01'})
    assert updated.status_code==200,updated.text
    assert updated.json()['tasks'][0]['due_date']==updated.json()['tasks'][1]['due_date']=='2026-11-15'
    assert updated.json()['tasks'][0]['status']=='done'
    cleared=client.patch(path+'/anchors',headers=headers,json={'receipt_date':None}).json()
    assert cleared['tasks'][0]['due_date']=='2026-11-20' and cleared['tasks'][1]['due_date'] is None
    assert [t['id'] for t in cleared['tasks']]==[t['id'] for t in tasks]
    assert [t['depends_on'] for t in cleared['tasks']]==[t['depends_on'] for t in tasks]
    assert [o['evidence'] for o in cleared['obligations']]==[o['evidence'] for o in before['obligations']]
    with client.app.state.database.documents() as repo:
        assert repo.complete(alice,UUID(path.rsplit('/',1)[1]),PreparedDocument(()),None) is False
    assert len(calls)==1
    assert client.delete(path,headers=headers).status_code==204
    for table in ('tasks','task_dependencies'):
        assert connection.execute(text(f'SELECT count(*) FROM {table} WHERE document_id=:d AND user_id=:u'),
            {'d':path.rsplit('/',1)[1],'u':alice}).scalar_one()==0


@pytest.mark.parametrize('boundary',['task','edge','anchor','status'])
def test_phase_four_sql_failures_roll_back_all_affected_rows(postgres_client,token_factory,boundary):
    from sqlalchemy import event
    from app.infrastructure.persistence.models import TaskRow,TaskDependencyRow
    client,(alice,_),connection=postgres_client
    attempted=[]
    def reject(*args):
        attempted.append(True)
        raise IntegrityError('private SQL',{},Exception('private content'))
    if boundary in ('task','edge'):
        model=TaskRow if boundary=='task' else TaskDependencyRow
        event.listen(model,'before_insert',reject)
        try:path,headers,_=phase_four_upload(client,alice,token_factory)
        finally:event.remove(model,'before_insert',reject)
        assert client.get(path+'/status',headers=headers).json()['error_code']=='persist_failed'
        for table in ('obligations','evidence','tasks','task_dependencies'):
            assert connection.execute(text(f'SELECT count(*) FROM {table} WHERE document_id=:d'),{'d':path.rsplit('/',1)[1]}).scalar_one()==0
    else:
        path,headers,_=phase_four_upload(client,alice,token_factory)
        before=client.get(path+'/analysis',headers=headers).json()
        event.listen(TaskRow,'before_update',reject)
        try:
            response=(client.patch(path+'/anchors',headers=headers,json={'receipt_date':'2026-11-01'}) if boundary=='anchor'
                else client.patch('/v1/tasks/'+before['tasks'][0]['id'],headers=headers,json={'status':'done'}))
        finally:event.remove(TaskRow,'before_update',reject)
        assert response.status_code==503
        assert client.get(path+'/analysis',headers=headers).json()==before
    assert attempted


@pytest.mark.parametrize('different_user',[True,False])
def test_phase_four_task_fks_prevent_cross_owner_or_document_edges(postgres_client,token_factory,different_user):
    client,(alice,bob),connection=postgres_client
    path,headers,_=phase_four_upload(client,alice,token_factory)
    other,other_headers,_=phase_four_upload(client,bob if different_user else alice,token_factory)
    a=client.get(path+'/analysis',headers=headers).json()['tasks'][0]['id']
    b=client.get(other+'/analysis',headers=other_headers).json()['tasks'][0]['id']
    with pytest.raises(IntegrityError),connection.begin_nested():
        connection.execute(text('INSERT INTO task_dependencies(task_id,depends_on_task_id,user_id,document_id) VALUES (:a,:b,:u,:d)'),
            {'a':a,'b':b,'u':alice,'d':path.rsplit('/',1)[1]})
