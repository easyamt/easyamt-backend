"""Application values, independent of HTTP, SQLAlchemy and JWT libraries."""
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID


class OutputLanguage(StrEnum):
    ENGLISH = "en"
    GERMAN = "de"
    SPANISH = "es"


class DocumentState(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    id: UUID


@dataclass(frozen=True, slots=True)
class Document:
    id: UUID
    user_id: UUID
    file_sha256: str
    output_language: OutputLanguage
    status: DocumentState
    created_at: datetime
    updated_at: datetime
    document_type: str | None = None
    detected_language: str | None = None
    page_count: int | None = None
    has_scanned_pages: bool = False
    letter_date: date | None = None
    receipt_date: date | None = None
    summary: str | None = None
    warnings: list[Any] = field(default_factory=list)
    stage: str | None = None
    error_code: str | None = None
    analyzed_at: datetime | None = None
