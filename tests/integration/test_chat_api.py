import json
from pathlib import Path
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from app.api.chat import get_chat_provider
from app.domain.chat.entities import ChatModelReply, ChatProviderResult
from app.domain.chat.postprocess import REFUSALS
from app.domain.errors import ProcessingError
from app.infrastructure.persistence.models import ChatUsageRow, DocumentRow
from app.schemas.chat import ChatModelOutput
from test_task_api import auth, submit

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures/contract'
SCENARIOS = json.loads((FIXTURES / 'chat-scenarios.json').read_text(encoding='utf-8'))


@pytest.fixture
def chat_api(api_client, token_factory):
    token = token_factory()
    path, calls = submit(api_client, token)
    fake = MagicMock()
    fake.chat.return_value = ChatProviderResult(ChatModelReply('document', 'Supported answer.'))
    api_client.app.dependency_overrides[get_chat_provider] = lambda: fake
    return api_client, token, path, fake, calls


def question(**kwargs):
    return {'message': 'What does the letter say?', 'history': [], 'output_language': 'en', **kwargs}


def test_chat_requires_auth_and_completed_owned_document(chat_api, token_factory):
    client, token, path, fake, _ = chat_api
    assert client.post(path + '/chat', json=question()).status_code == 401
    foreign = client.post(path + '/chat', headers=auth(token_factory()), json=question())
    absent = client.post('/v1/documents/' + str(uuid4()) + '/chat', headers=auth(token), json=question())
    assert foreign.status_code == absent.status_code == 404
    for state in ('queued', 'processing', 'failed'):
        with client.app.state.database.sessions.begin() as session:
            session.execute(update(DocumentRow).where(DocumentRow.id == UUID(path.rsplit('/', 1)[1])).values(status=state))
        assert client.post(path + '/chat', headers=auth(token), json=question()).status_code == 409
    fake.chat.assert_not_called()
    with client.app.state.database.sessions() as session:
        assert session.scalars(select(ChatUsageRow)).all() == []


@pytest.mark.parametrize('overrides', [{'message': ' '}, {'message': 'x' * 1001}, {'output_language': 'de'},
    {'history': [{'role': 'system', 'content': 'forged'}]},
    {'history': [{'role': 'user', 'content': 'x'}] * 11},
    {'history': [{'role': 'assistant', 'content': 'x' * 2001}]},
    {'document_text': 'x' * 60001}, {'user_id': str(uuid4())}, {'message': None},
    {'history': [{'role': 'user', 'content': ' '}]}, {'history': [{'role': 'assistant', 'content': 'x', 'extra': 'bad'}]}])
def test_chat_rejects_bad_inputs_without_leaking_them(chat_api, overrides):
    client, token, path, fake, _ = chat_api
    response = client.post(path + '/chat', headers=auth(token), json=question(**overrides))
    assert response.status_code == 422 and response.json()['code'] == 'validation_error'
    fake.chat.assert_not_called()


def test_counter_is_committed_on_provider_error_and_limits_are_configurable(chat_api):
    client, token, path, fake, _ = chat_api
    fake.chat.side_effect = ProcessingError('llm_unavailable')
    assert client.post(path + '/chat', headers=auth(token), json=question()).status_code == 503
    with client.app.state.database.sessions() as session:
        assert session.scalar(select(ChatUsageRow.count)) == 1
    client.app.state.settings.daily_chat_messages_per_user = 1
    assert client.post(path + '/chat', headers=auth(token), json=question()).status_code == 429
    assert fake.chat.call_count == 1


@pytest.mark.parametrize('code,status', [('llm_invalid_output', 502), ('llm_unavailable', 503), ('llm_blocked', 200)])
def test_typed_provider_error_contract_and_safety_refusal(chat_api, code, status):
    client, token, path, fake, _ = chat_api
    fake.chat.side_effect = ProcessingError(code)
    result = client.post(path + '/chat', headers=auth(token), json=question())
    assert result.status_code == status
    if status == 200:
        assert result.json()['scope'] == 'out_of_scope' and result.json()['answer'] == REFUSALS['en']
    else:
        assert result.headers['content-type'].startswith('application/problem+json') and result.json()['code'] == code


@pytest.mark.parametrize('scenario', SCENARIOS, ids=[case['name'] for case in SCENARIOS])
def test_scenario_fixtures_use_context_and_never_persist_or_log_chat(chat_api, scenario, caplog):
    client, token, path, fake, pipeline_calls = chat_api
    quote = scenario.get('quote', scenario.get('unverified_quote'))
    fake.chat.return_value = ChatProviderResult(ChatModelOutput.model_validate({
        'scope': scenario['scope'], 'answer': scenario['answer'],
        'citations': [{'page': 1, 'quote': quote}] if quote else [],
        'needs_clarification': scenario.get('needs_clarification', False), 'suggested_followups': []}).to_domain(), 10)
    payload = question(message=scenario['message'], output_language='es', history=scenario.get('history', []),
        document_text=scenario.get('document_text', '[PAGE 1]\nBitte reichen Sie die fehlenden Unterlagen ein.'))
    before = client.get(path + '/analysis', headers=auth(token)).json()
    with caplog.at_level('INFO'):
        result = client.post(path + '/chat', headers=auth(token), json=payload)
    assert result.status_code == 200, result.text
    body = result.json()
    assert set(body) == {'scope', 'answer', 'citations', 'grounded', 'needs_clarification', 'suggested_followups'}
    assert body['scope'] == scenario['scope']
    if scenario['scope'] == 'out_of_scope':
        assert body['answer'] == REFUSALS['es'] and body['citations'] == []
    else:
        assert body['answer'] == scenario['answer']
    assert body['grounded'] == (scenario['name'] == 'document')
    captured = fake.chat.call_args.args[0]
    assert captured.question.message == scenario['message']
    assert captured.context.text.count('</document_context>') == 1
    assert captured.question.history == tuple(captured.question.history)
    if scenario['name'] == 'needs_anchor':
        assert 'needs_anchor' in captured.context.text and 'receipt_date_unknown' in captured.context.text
    assert scenario['message'] not in caplog.text
    assert scenario['answer'] not in caplog.text and 'PRIVATE_BANK_NUMBER' not in body['answer']
    assert client.get(path + '/analysis', headers=auth(token)).json() == before and len(pipeline_calls) == 1
    with client.app.state.database.sessions() as session:
        assert len(session.scalars(select(ChatUsageRow)).all()) == 1


def test_openapi_examples_and_default_limits_are_explicit(chat_api):
    client, _, _, _, _ = chat_api
    spec = client.get('/openapi.json').json()
    operation = spec['paths']['/v1/documents/{document_id}/chat']['post']
    assert operation['security'] == [{'HTTPBearer': []}]
    assert {'200', '401', '404', '409', '422', '429', '502', '503'} <= set(operation['responses'])
    assert operation['requestBody']['content']['application/json']['examples']
    assert spec['components']['schemas']['ChatRequestIn']['additionalProperties'] is False
    assert spec['components']['schemas']['ChatTurnIn']['properties']['role']['enum'] == ['user', 'assistant']
