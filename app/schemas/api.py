"""Compatible metadata contract and additive phase-two candidates; no ORM exposure."""
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.entities import DocumentState, OutputLanguage


class DocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$", description="Client-supplied hash; not verified against PDF bytes in phase one.")
    output_language: OutputLanguage | None = None
    receipt_date: date | None = None


class UploadOptions(BaseModel):
    model_config = ConfigDict(extra='forbid')
    output_language: OutputLanguage | None = None
    receipt_date: date | None = None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    file_sha256: str
    output_language: OutputLanguage
    status: DocumentState
    stage: str | None
    error_code: str | None
    document_type: str | None
    detected_language: str | None
    page_count: int | None
    has_scanned_pages: bool
    letter_date: date | None
    receipt_date: date | None
    summary: str | None
    warnings: list[Any]
    analyzed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class Problem(BaseModel):
    type: Literal["about:blank"] = "about:blank"
    title: str
    status: int
    code: str
    detail: str
    request_id: str


class CandidateEvidenceOut(BaseModel):
    id: UUID
    page: int
    quote: str
    verification: str
    match_score: float | None
    boxes: list[dict[str, float]] | None


class CandidateDeadlineOut(BaseModel):
    kind: str
    date: date | None
    amount: int | None
    unit: str | None
    anchor: str | None
    anchor_text: str | None
    quote: str | None
    status: str
    due_date: date | None


class CandidateObligationOut(BaseModel):
    id: UUID
    local_id: str
    action: str
    description: str | None
    required_documents: list[str]
    consequence: str | None
    conditions: str | None
    payment_text: str | None
    confidence_label: str | None
    deadline: CandidateDeadlineOut
    verification: str | None
    evidence: list[CandidateEvidenceOut]


class DocumentAnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    document: DocumentOut
    obligations: list[CandidateObligationOut]
    interpretation_verified: Literal[False] = False
