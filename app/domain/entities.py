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


@dataclass(frozen=True, slots=True)
class PageInfo:
    number: int
    width: float
    height: float
    digital_chars: int
    image_coverage: float
    needs_visual: bool
    source: str
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PageContent:
    info: PageInfo
    text: str = field(repr=False)
    blocks: tuple[dict[str, Any], ...] = field(default=(), repr=False)
    words: tuple[dict[str, Any], ...] = field(default=(), repr=False)
    image_png: bytes | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class PreparedDocument:
    pages: tuple[PageContent, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class Interpretation:
    """JSON-compatible, schema-validated candidate data from the adapter, not facts."""
    document_type: str
    detected_language: str
    sender_name: str | None
    reference_number: str | None
    letter_date: date | None
    summary: str = field(repr=False)
    obligations: tuple[dict[str, Any], ...] = field(repr=False)
    uncertainties: tuple[dict[str, str], ...] = field(repr=False)
    page_texts: tuple[dict[str, Any], ...] = field(repr=False)
    validation_warnings: tuple[dict[str, Any], ...] = ()
    tasks: tuple[dict[str, Any], ...] = field(default=(), repr=False)
    task_plan: Any = field(default=None, repr=False)
    important_locations: tuple[dict[str, Any], ...] = field(default=(), repr=False)


@dataclass(frozen=True, slots=True)
class Analysis:
    document: Document
    obligations: tuple[dict[str, Any], ...] = field(repr=False)
    interpretation_verified: bool = False
    tasks: tuple[dict[str, Any], ...] = field(default=(), repr=False)
    important_locations: tuple[dict[str, Any], ...] = field(default=(), repr=False)


@dataclass(frozen=True, slots=True)
class ProcessingLimits:
    max_bytes: int = 5242880
    stale_seconds: int = 300
    concurrent_jobs: int = 2
    per_user_daily: int = 5
    global_daily: int = 200
