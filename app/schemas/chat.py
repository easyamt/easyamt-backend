"""Strict HTTP and model contracts; no client can select a document owner."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.chat.entities import ChatModelReply, Citation


class ChatTurnIn(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)
    role: Literal['user', 'assistant']
    content: str = Field(min_length=1, repr=False)


class ChatRequestIn(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)
    message: str = Field(min_length=1, repr=False, description='Bounded by CHAT_MAX_MESSAGE_CHARS.')
    history: list[ChatTurnIn] = Field(default_factory=list, repr=False,
                                     description='Untrusted history; bounded by CHAT_MAX_HISTORY_TURNS.')
    output_language: Literal['es', 'en']
    document_text: str | None = Field(default=None, repr=False,
        description='Optional, untrusted browser extraction with [PAGE n] labels. Never persisted.')


class ChatCitationOut(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True, from_attributes=True)
    page: int | None = Field(ge=1)
    quote: str = Field(repr=False)


class ChatModelOutput(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)
    scope: Literal['document', 'general_duties', 'mixed', 'out_of_scope']
    answer: str = Field(max_length=3000, repr=False)
    citations: list[ChatCitationOut] = Field(max_length=3, repr=False)
    needs_clarification: bool
    suggested_followups: list[Annotated[str, Field(max_length=120)]] = Field(max_length=3, repr=False)

    def to_domain(self) -> ChatModelReply:
        return ChatModelReply(self.scope, self.answer,
            tuple(Citation(item.page, item.quote) for item in self.citations), self.needs_clarification,
            tuple(self.suggested_followups))


class ChatResponseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    scope: Literal['document', 'general_duties', 'mixed', 'out_of_scope']
    answer: str
    citations: list[ChatCitationOut]
    grounded: bool
    needs_clarification: bool
    suggested_followups: list[str]
