from dataclasses import dataclass, field
from typing import Literal

ChatLanguage = Literal['es', 'en']
ChatScope = Literal['document', 'general_duties', 'mixed', 'out_of_scope']


@dataclass(frozen=True)
class ChatLimits:
    message_chars: int = 1000
    history_turns: int = 10
    history_chars: int = 2000
    document_chars: int = 60000
    context_chars: int = 100000
    daily_messages: int = 50
    evidence_threshold: int = 90


@dataclass(frozen=True)
class ChatTurn:
    role: Literal['user', 'assistant']
    content: str = field(repr=False)


@dataclass(frozen=True)
class ChatInput:
    message: str = field(repr=False)
    history: tuple[ChatTurn, ...] = field(default=(), repr=False)
    output_language: ChatLanguage = 'en'
    document_text: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Citation:
    page: int | None
    quote: str = field(repr=False)


@dataclass(frozen=True)
class ChatContext:
    text: str = field(repr=False)
    sources: tuple[Citation, ...] = field(repr=False)


@dataclass(frozen=True)
class ChatModelRequest:
    context: ChatContext = field(repr=False)
    question: ChatInput = field(repr=False)


@dataclass(frozen=True)
class ChatModelReply:
    scope: ChatScope
    answer: str = field(repr=False)
    citations: tuple[Citation, ...] = field(default=(), repr=False)
    needs_clarification: bool = False
    suggested_followups: tuple[str, ...] = field(default=(), repr=False)


@dataclass(frozen=True)
class ChatProviderResult:
    reply: ChatModelReply = field(repr=False)
    total_tokens: int | None = None


@dataclass(frozen=True)
class ChatAnswer:
    scope: ChatScope
    answer: str = field(repr=False)
    citations: tuple[Citation, ...] = field(repr=False)
    grounded: bool
    needs_clarification: bool
    suggested_followups: tuple[str, ...] = field(repr=False)
