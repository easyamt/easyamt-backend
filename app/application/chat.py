"""No message persistence; counter commits before invoking the provider."""
from collections.abc import Callable
from datetime import date
from uuid import UUID

from app.domain.chat.context_builder import build_context
from app.domain.chat.entities import ChatAnswer, ChatInput, ChatLimits, ChatModelReply, ChatModelRequest
from app.domain.chat.policy import validate_request
from app.domain.chat.postprocess import postprocess
from app.domain.entities import DocumentState
from app.domain.errors import ChatRejected, DocumentNotFound, DocumentNotReady, ProcessingError
from app.domain.ports import ChatUsageRepository, DocumentStore, LLMProvider


class ChatWithDocument:
    def __init__(self, store: DocumentStore, usage: ChatUsageRepository, provider: LLMProvider,
                 limits: ChatLimits, usage_date: Callable[[], date]):
        self.store, self.usage, self.provider = store, usage, provider
        self.limits, self.usage_date = limits, usage_date

    def execute(self, user_id: UUID, document_id: UUID, request: ChatInput) -> ChatAnswer:
        request = validate_request(request, self.limits)
        with self.store.documents() as repository:
            document = repository.get(user_id, document_id)
            if document is None:
                raise DocumentNotFound
            if document.status != DocumentState.COMPLETED:
                raise DocumentNotReady
        count = self.usage.increment_and_get(user_id, self.usage_date())
        if count > self.limits.daily_messages:
            raise ChatRejected('quota_exceeded', 429)
        with self.store.documents() as repository:
            analysis = repository.analysis(user_id, document_id)
        context = build_context(analysis, request, self.limits)
        try:
            result = self.provider.chat(ChatModelRequest(context, request))
            reply = result.reply
        except ProcessingError as exc:
            if exc.code != 'llm_blocked':
                code = 'llm_invalid_output' if exc.code == 'llm_invalid_output' else 'llm_unavailable'
                raise ChatRejected(code, 502 if code == 'llm_invalid_output' else 503) from None
            reply = ChatModelReply('out_of_scope', '')
        return postprocess(reply, context, request.output_language, self.limits.evidence_threshold)
