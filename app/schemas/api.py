"""Compatible metadata contract and additive phase-two candidates; no ORM exposure."""
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator
import re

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


class AnchorUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    receipt_date: date | None = None
    letter_date: date | None = None

    @field_validator('receipt_date', 'letter_date', mode='before')
    @classmethod
    def iso_date_only(cls, value):
        if value is not None and (not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value)):
            raise ValueError('Use an ISO calendar date or null')
        return value

    @model_validator(mode='after')
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError('Supply at least one anchor field')
        return self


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

    @computed_field
    @property
    def progress(self) -> int:
        if self.status == 'completed':
            return 100
        if self.status == 'failed':
            return 0
        return {'inspecting':10,'extracting':25,'interpreting':70,'validating':85,'planning':92,'persisting':97}.get(self.stage,0)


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
    verification: Literal['verified', 'page_only', 'unverified']
    match_score: float | None = Field(ge=0, le=100)
    boxes: list[dict[str, float]] | None


class CandidateDeadlineOut(BaseModel):
    kind: Literal['none', 'absolute', 'relative']
    date: date | None
    amount: int | None
    unit: str | None
    anchor: str | None
    anchor_text: str | None
    quote: str | None
    status: Literal['none', 'resolved', 'needs_anchor', 'unresolvable']
    due_date: date | None
    overdue: bool = False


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
    verification: Literal['verified', 'page_only', 'unverified'] | None
    evidence: list[CandidateEvidenceOut]


class LocationCoordinatesOut(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class ImportantLocationOut(BaseModel):
    id: UUID
    name: str
    category: Literal["public_office", "court", "school", "hospital", "police", "other"]
    address: str | None
    city: str | None
    country: str | None
    source_page: int | None
    source_quote: str | None
    confidence: Literal["high", "medium", "low"] | None
    geocoding_status: Literal["resolved", "ambiguous", "not_found", "unavailable"]
    normalized_address: str | None
    coordinates: LocationCoordinatesOut | None


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: Literal['todo', 'done']


class TaskOut(BaseModel):
    id: UUID
    obligation_id: UUID | None
    title: str
    description: str | None
    priority: Literal['high', 'medium', 'low']
    due_date: date | None
    position: int
    status: Literal['todo', 'done']
    completed_at: datetime | None
    depends_on: list[UUID]
    blocked_by: list[UUID]
    blocked: bool


class DocumentAnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    document: DocumentOut
    obligations: list[CandidateObligationOut]
    interpretation_verified: Literal[False] = False
    tasks: list[TaskOut] = Field(default_factory=list)
    important_locations: list[ImportantLocationOut] = Field(default_factory=list)


class DocumentDetailOut(DocumentOut):
    obligations: list[CandidateObligationOut]
    interpretation_verified: Literal[False] = False
    tasks: list[TaskOut] = Field(default_factory=list)
