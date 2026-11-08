from dataclasses import replace

from app.domain.chat.entities import ChatInput, ChatLimits, ChatTurn
from app.domain.errors import ChatRejected


def trim_history(history: tuple[ChatTurn, ...], limit: int) -> tuple[ChatTurn, ...]:
    return history[-limit:] if limit else ()


def validate_request(request: ChatInput, limits: ChatLimits) -> ChatInput:
    if request.output_language not in ('es', 'en') or len(request.history) > limits.history_turns:
        raise ChatRejected('validation_error', 422)
    if not request.message.strip() or len(request.message) > limits.message_chars:
        raise ChatRejected('validation_error', 422)
    for turn in request.history:
        if (turn.role not in ('user', 'assistant') or not turn.content.strip()
                or len(turn.content) > limits.history_chars):
            raise ChatRejected('validation_error', 422)
    if request.document_text is not None and len(request.document_text) > limits.document_chars:
        raise ChatRejected('validation_error', 422)
    history = tuple(replace(turn, content=turn.content.strip())
                    for turn in trim_history(request.history, limits.history_turns))
    return replace(request, message=request.message.strip(), history=history)
