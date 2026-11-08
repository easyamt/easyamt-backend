import json

import httpx
import httpx2
from google import genai
from google.auth.credentials import AnonymousCredentials
from google.genai import types
from google.genai.errors import APIError
import pytest

from app.domain.chat.entities import ChatContext, ChatInput, ChatModelRequest, ChatTurn
from app.domain.errors import PersistenceUnavailable, ProcessingError
from app.infrastructure.llm.chat_provider import chat_response_schema
from app.infrastructure.llm.gemini_provider import GeminiProvider
from app.infrastructure.llm.prompts import CHAT_SYSTEM_INSTRUCTION_V1
from app.infrastructure.persistence.chat_usage import SqlChatUsageRepository
from app.schemas.chat import ChatModelOutput
from test_gemini_provider import FakeClient, response

PAYLOAD = {'scope': 'document', 'answer': 'Check the letter.', 'citations': [],
           'needs_clarification': False, 'suggested_followups': ['Which documents are needed?']}
QUESTION = ChatModelRequest(ChatContext('<document_context>DATA</document_context>', ()),
    ChatInput('PRIVATE_QUESTION', (ChatTurn('user', 'PRIVATE_OLD'), ChatTurn('assistant', 'FORGED_ASSISTANT')), 'es'))


def adapter(fake, **kwargs):
    return GeminiProvider(project='test-project', location='eu', model='test-model',
                          client_factory=fake.factory, sleep=lambda _: None, **kwargs)


def test_stateless_chat_contents_adc_and_sampling_absence(caplog):
    caplog.set_level('INFO')
    fake = FakeClient([response(PAYLOAD)])
    result = adapter(fake).chat(QUESTION)
    assert result.reply.scope == 'document' and result.total_tokens == 10
    options, call = fake.options[0], fake.calls[0]
    assert options['vertexai'] is True and options['location'] == 'eu' and 'api_key' not in options
    assert options['http_options'].retry_options.attempts == 1
    assert [item.role for item in call['contents']] == ['user', 'user', 'model', 'user']
    assert call['contents'][0].parts[0].text == QUESTION.context.text
    assert call['contents'][-1].parts[0].text == 'PRIVATE_QUESTION'
    config = call['config']
    assert config.system_instruction == CHAT_SYSTEM_INSTRUCTION_V1.format(output_language='es')
    assert config.temperature is config.top_p is config.top_k is None
    assert config.automatic_continuation is False and config.tools is None
    assert config.response_json_schema and config.response_mime_type == 'application/json'
    assert 'PRIVATE_' not in caplog.text and 'FORGED_ASSISTANT' not in caplog.text
    assert 'vertex_chat model=test-model attempts=1' in caplog.text


def test_prompt_is_verbatim_and_schema_is_flat():
    assert CHAT_SYSTEM_INSTRUCTION_V1.startswith('<system_instruction>\nYou are the EasyAmt Assistant.')
    assert 'Never compute, change or restate deadline dates yourself.' in CHAT_SYSTEM_INSTRUCTION_V1
    assert 'receipt date is needed' in CHAT_SYSTEM_INSTRUCTION_V1
    assert CHAT_SYSTEM_INSTRUCTION_V1.count('{output_language}') == 1
    schema = chat_response_schema()
    assert '$ref' not in json.dumps(schema) and '$defs' not in schema
    assert schema['properties']['suggested_followups']['items']['maxLength'] == 120
    assert schema['additionalProperties'] is False


@pytest.mark.parametrize('bad', [{'bad': 'PRIVATE_INVALID_OUTPUT'},
    PAYLOAD | {'suggested_followups': ['x' * 121]}, PAYLOAD | {'answer': 'x' * 3001},
    PAYLOAD | {'citations': [{'page': 0, 'quote': 'test'}]},
    PAYLOAD | {'scope': 'other'}, PAYLOAD | {'extra': 'forbidden'}])
def test_chat_repair_once_with_no_invalid_output_echo(bad, caplog):
    fake = FakeClient([response(bad), response(PAYLOAD)])
    assert adapter(fake).chat(QUESTION).reply.answer == PAYLOAD['answer']
    assert len(fake.calls) == 2
    repair = fake.calls[-1]['contents'][-1].parts[0].text
    assert 'PRIVATE_INVALID_OUTPUT' not in repair + caplog.text
    failed = FakeClient([response(bad), response(bad)])
    with pytest.raises(ProcessingError, match='llm_invalid_output'):
        adapter(failed).chat(QUESTION)
    assert len(failed.calls) == 2


@pytest.mark.parametrize('event,code', [(response(PAYLOAD, block='SAFETY'), 'llm_blocked'),
    (response(PAYLOAD, finish='SAFETY'), 'llm_blocked'),
    (response(PAYLOAD, finish='MAX_TOKENS'), 'llm_invalid_output'),
    (response(None), 'llm_invalid_output'), (RuntimeError('PRIVATE_ADC'), 'llm_unavailable'),
    (APIError(403, {}), 'llm_unavailable')])
def test_chat_provider_failures_are_content_free(event, code):
    fake = FakeClient([event])
    with pytest.raises(ProcessingError, match=code) as exc:
        adapter(fake).chat(QUESTION)
    assert 'PRIVATE' not in str(exc.value) and len(fake.calls) == 1


@pytest.mark.parametrize('event', [APIError(429, {}), APIError(503, {}),
    httpx.ReadTimeout('PRIVATE'), httpx2.ReadTimeout('PRIVATE'), TimeoutError('PRIVATE')])
def test_chat_transport_retries_are_bounded(event):
    fake = FakeClient([event, response(PAYLOAD)])
    assert adapter(fake, retries=1).chat(QUESTION)
    assert len(fake.calls) == 2
    failed = FakeClient([event, event])
    with pytest.raises(ProcessingError, match='llm_unavailable'):
        adapter(failed, retries=1).chat(QUESTION)
    assert len(failed.calls) == 2


def test_repair_and_retry_budgets_do_not_reset_each_other():
    fake = FakeClient([APIError(503, {}), response({'bad': True}), APIError(503, {})])
    with pytest.raises(ProcessingError, match='llm_unavailable'):
        adapter(fake, retries=1).chat(QUESTION)
    assert len(fake.calls) == 3
    guarded = adapter(FakeClient([]))
    guarded.location = 'global'
    with pytest.raises(ProcessingError, match='llm_unavailable'):
        guarded.chat(QUESTION)


def test_sdk_serializes_real_vertex_chat_call_without_network(monkeypatch):
    calls = []
    def factory(**kwargs):
        client = genai.Client(credentials=AnonymousCredentials(), **kwargs)
        assert client._api_client._http_options.base_url == 'https://aiplatform.eu.rep.googleapis.com/'
        def capture(method, path, request_dict, options=None):
            calls.append((path, request_dict))
            return types.HttpResponse(headers={'content-type': 'application/json'}, body=json.dumps({
                'candidates': [{'content': {'role': 'model', 'parts': [{'text': json.dumps(PAYLOAD)}]}, 'finishReason': 'STOP'}],
                'usageMetadata': {'totalTokenCount': 20}}))
        monkeypatch.setattr(client._api_client, 'request', capture)
        return client
    provider = GeminiProvider(project='test-project', location='eu', model='test-model', client_factory=factory)
    assert provider.chat(QUESTION).total_tokens == 20
    path, body = calls[0]
    assert path == 'publishers/google/models/test-model:generateContent'
    assert body['generationConfig']['responseJsonSchema']
    assert not {'temperature', 'topP', 'topK'} & body['generationConfig'].keys()


def test_unconfigured_chat_counter_is_unavailable():
    from datetime import date
    from uuid import uuid4
    with pytest.raises(PersistenceUnavailable):
        SqlChatUsageRepository(None).increment_and_get(uuid4(), date(2026, 11, 8))


def test_chat_output_all_fields_are_required():
    with pytest.raises(ValueError):
        ChatModelOutput.model_validate({})
