from concurrent.futures import ThreadPoolExecutor
from datetime import date
from unittest.mock import MagicMock
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import sessionmaker
import pytest

from app.api.chat import get_chat_provider
from app.domain.chat.entities import ChatModelReply, ChatProviderResult
from app.domain.errors import ProcessingError
from app.infrastructure.persistence.chat_usage import SqlChatUsageRepository
import test_postgres_documents as pg_fixtures
from test_task_api import auth, submit

pg_engine = pg_fixtures.pg_engine
postgres_client = pg_fixtures.postgres_client


def test_postgres_chat_51st_message_quota_is_owner_scoped_and_never_logs_content(postgres_client, token_factory, caplog):
    client, (alice, bob), connection = postgres_client
    token = token_factory(alice)
    path, _ = submit(client, token)
    fake = MagicMock()
    fake.chat.return_value = ChatProviderResult(ChatModelReply('general_duties', 'General information.'))
    client.app.dependency_overrides[get_chat_provider] = lambda: fake
    payload = {'message': 'PRIVATE_CHAT_MESSAGE', 'output_language': 'en', 'history': []}
    assert client.post(path + '/chat', json=payload).status_code == 401
    assert client.post(path + '/chat', headers=auth(token_factory(bob)), json=payload).status_code == 404
    with caplog.at_level('INFO'):
        for _ in range(50):
            response = client.post(path + '/chat', headers=auth(token), json=payload)
            assert response.status_code == 200, response.text
        over = client.post(path + '/chat', headers=auth(token), json=payload)
    assert over.status_code == 429 and over.json()['code'] == 'quota_exceeded'
    assert fake.chat.call_count == 50
    assert 'PRIVATE_CHAT_MESSAGE' not in caplog.text and 'General information.' not in caplog.text
    rows = connection.execute(text('SELECT user_id,count FROM chat_usage')).all()
    assert rows == [(alice, 51)]
    columns = connection.execute(text("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='chat_usage'")).scalars().all()
    assert set(columns) == {'user_id', 'usage_date', 'count'}


def test_postgres_provider_failure_keeps_committed_counter(postgres_client, token_factory):
    client, (alice, _), connection = postgres_client
    token = token_factory(alice)
    path, _ = submit(client, token)
    fake = MagicMock()
    fake.chat.side_effect = ProcessingError('llm_unavailable')
    client.app.dependency_overrides[get_chat_provider] = lambda: fake
    assert client.post(path + '/chat', headers=auth(token), json={'message': 'q', 'output_language': 'en'}).status_code == 503
    assert connection.execute(text('SELECT count FROM chat_usage WHERE user_id=:u'), {'u': alice}).scalar_one() == 1


def test_atomic_upsert_concurrent_requests_and_owner_only_rls(pg_engine):
    alice, bob = uuid4(), uuid4()
    day = date(2026, 11, 8)
    with pg_engine.begin() as connection:
        connection.execute(text('INSERT INTO auth.users(id) VALUES (:a),(:b)'), {'a': alice, 'b': bob})
    repository = SqlChatUsageRepository(sessionmaker(bind=pg_engine))
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            counts = list(pool.map(lambda _: repository.increment_and_get(alice, day), range(32)))
        assert sorted(counts) == list(range(1, 33))
        assert repository.increment_and_get(alice, date(2026, 11, 9)) == 1
        assert repository.increment_and_get(bob, day) == 1
        pg_fixtures.apply_migrations(pg_engine)
        with pg_engine.begin() as connection:
            assert connection.execute(text('SELECT count FROM chat_usage WHERE user_id=:u AND usage_date=:d'), {'u': alice, 'd': day}).scalar_one() == 32
            connection.exec_driver_sql('GRANT UPDATE,INSERT ON chat_usage TO authenticated')
            connection.exec_driver_sql('SET LOCAL ROLE authenticated')
            connection.execute(text("SELECT set_config('request.jwt.claim.sub', :u, true)"), {'u': str(alice)})
            assert set(connection.execute(text('SELECT user_id FROM chat_usage')).scalars()) == {alice}
            assert connection.execute(text('UPDATE chat_usage SET count=0 WHERE user_id=:u'), {'u': alice}).rowcount == 0
            with pytest.raises(ProgrammingError) as denied, connection.begin_nested():
                connection.execute(text('INSERT INTO chat_usage(user_id,usage_date,count) VALUES (:u,:d,1)'),
                                   {'u': alice, 'd': date(2026, 11, 10)})
            assert denied.value.orig.sqlstate == '42501'
            connection.exec_driver_sql('RESET ROLE')
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(text('UPDATE chat_usage SET count=-1 WHERE user_id=:u'), {'u': alice})
        with pg_engine.begin() as connection:
            connection.execute(text('DELETE FROM auth.users WHERE id=:a'), {'a': alice})
            assert connection.execute(text('SELECT count(*) FROM chat_usage WHERE user_id=:u'), {'u': alice}).scalar_one() == 0
    finally:
        with pg_engine.begin() as connection:
            connection.execute(text('DELETE FROM auth.users WHERE id IN (:a,:b)'), {'a': alice, 'b': bob})
