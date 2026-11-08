from datetime import datetime
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request

from app.api.deps import CurrentUser
from app.api.problems import problem_responses
from app.application.chat import ChatWithDocument
from app.domain.chat.entities import ChatInput, ChatLimits, ChatTurn
from app.domain.ports import LLMProvider
from app.schemas.chat import ChatRequestIn, ChatResponseOut

router = APIRouter(prefix='/v1/documents', tags=['document chat'],
                   responses=problem_responses(401, 404, 409, 422, 429, 502, 503))


def get_chat_provider(request: Request) -> LLMProvider:
    return request.app.state.chat_provider


@router.post('/{document_id}/chat', response_model=ChatResponseOut,
    summary='Ask about one owned completed document; conversation is never stored',
    openapi_extra={'requestBody': {'content': {'application/json': {'examples': {
        'document_question': {'value': {'message': '¿Qué documentos debo entregar?', 'history': [],
                                       'output_language': 'es', 'document_text': None}}
    }}}}}, responses={200: {'description': 'Context-checked reply, including a localized refusal for out-of-scope questions',
        'content': {'application/json': {'example': {'scope': 'document', 'answer': 'Consulta los documentos indicados en la carta.',
            'citations': [], 'grounded': False, 'needs_clarification': False, 'suggested_followups': []}}}}})
def chat_with_document(document_id: UUID, body: ChatRequestIn, request: Request, user: CurrentUser,
                       provider: Annotated[LLMProvider, Depends(get_chat_provider)]) -> ChatResponseOut:
    settings = request.app.state.settings
    limits = ChatLimits(message_chars=settings.chat_max_message_chars,
        history_turns=settings.chat_max_history_turns, history_chars=settings.chat_max_history_chars_per_turn,
        document_chars=settings.chat_max_document_text_chars, context_chars=settings.chat_max_context_chars,
        daily_messages=settings.daily_chat_messages_per_user, evidence_threshold=settings.evidence_fuzzy_threshold)
    service = ChatWithDocument(request.app.state.database, request.app.state.chat_usage_repository(),
        provider, limits, lambda: datetime.now(ZoneInfo(settings.app_timezone)).date())
    result = service.execute(user.id, document_id, ChatInput(body.message,
        tuple(ChatTurn(turn.role, turn.content) for turn in body.history), body.output_language, body.document_text))
    return ChatResponseOut.model_validate(result)
