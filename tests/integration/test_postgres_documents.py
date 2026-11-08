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
