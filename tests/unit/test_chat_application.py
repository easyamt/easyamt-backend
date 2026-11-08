from datetime import date
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.application.chat import ChatWithDocument
from app.domain.chat.entities import ChatInput, ChatLimits, ChatModelReply, ChatProviderResult, Citation
from app.domain.chat.postprocess import REFUSALS
from app.domain.errors import ChatRejected, DocumentNotFound, DocumentNotReady, ProcessingError
from app.domain.ports import ChatUsageRepository, DocumentStore, LLMProvider
from test_chat_domain import QUOTE, analysis


@pytest.fixture
def chat():
    store, usage, provider = MagicMock(spec=DocumentStore), MagicMock(spec=ChatUsageRepository), MagicMock(spec=LLMProvider)
    repository = store.documents.return_value.__enter__.return_value
    repository.get.return_value = analysis().document
    repository.analysis.return_value = analysis()
    usage.increment_and_get.return_value = 1
    provider.chat.return_value = ChatProviderResult(ChatModelReply('document', 'Supported', (Citation(1, QUOTE),)), 10)
    service = ChatWithDocument(store, usage, provider, ChatLimits(), lambda: date(2026, 11, 8))
    return service, repository, usage, provider


def test_success_uses_owned_analysis_and_increments_before_inference(chat):
    service, repo, usage, provider = chat
    user, document = uuid4(), uuid4()
    def answer(request):
        usage.increment_and_get.assert_called_once_with(user, date(2026, 11, 8))
        assert '<document_context>' in request.context.text
        return ChatProviderResult(ChatModelReply('document', 'Supported', (Citation(1, QUOTE),)))
    provider.chat.side_effect = answer
    result = service.execute(user, document, ChatInput('Question'))
    assert result.grounded and result.answer == 'Supported'
    repo.get.assert_called_once_with(user, document)
    repo.analysis.assert_called_once_with(user, document)


@pytest.mark.parametrize('state,error', [(None, DocumentNotFound), ('queued', DocumentNotReady),
                                        ('processing', DocumentNotReady), ('failed', DocumentNotReady)])
def test_absent_foreign_and_unready_documents_never_consume_quota_or_call_llm(chat, state, error):
    service, repo, usage, provider = chat
    if state is None:
        repo.get.return_value = None
    else:
        repo.get.return_value = MagicMock(status=state)
    with pytest.raises(error):
        service.execute(uuid4(), uuid4(), ChatInput('Question'))
    usage.increment_and_get.assert_not_called()
    provider.chat.assert_not_called()


def test_quota_counter_is_atomic_port_and_excess_never_calls_model(chat):
    service, repo, usage, provider = chat
    usage.increment_and_get.return_value = 51
    with pytest.raises(ChatRejected) as exc:
        service.execute(uuid4(), uuid4(), ChatInput('Question'))
    assert exc.value.code == 'quota_exceeded' and exc.value.status == 429
    provider.chat.assert_not_called()
    repo.analysis.assert_not_called()


@pytest.mark.parametrize('code,status', [('llm_unavailable', 503), ('llm_invalid_output', 502), ('analysis_timeout', 503)])
def test_model_errors_remain_typed_and_counter_is_not_undone(chat, code, status):
    service, _, usage, provider = chat
    provider.chat.side_effect = ProcessingError(code)
    with pytest.raises(ChatRejected) as exc:
        service.execute(uuid4(), uuid4(), ChatInput('Question'))
    assert exc.value.status == status
    usage.increment_and_get.assert_called_once()


def test_safety_block_is_localized_normal_reply(chat):
    service, _, _, provider = chat
    provider.chat.side_effect = ProcessingError('llm_blocked')
    answer = service.execute(uuid4(), uuid4(), ChatInput('Question', output_language='es'))
    assert answer.scope == 'out_of_scope' and answer.answer == REFUSALS['es']


def test_validation_happens_before_io(chat):
    service, repo, _, provider = chat
    with pytest.raises(ChatRejected):
        service.execute(uuid4(), uuid4(), ChatInput(' '))
    repo.get.assert_not_called()
    provider.chat.assert_not_called()
