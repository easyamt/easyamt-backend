"""ADR-004/016: structural validation only. No evidence/deadline verification."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

from app.domain.entities import Interpretation


class StrictOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class DeadlineMention(StrictOutput):
    kind: Literal["none", "absolute", "relative"]
    date: date | None
    amount: int | None = Field(ge=1, le=10000)
    unit: Literal["days", "weeks", "months", "business_days"] | None
    anchor: Literal["receipt", "letter_date", "other"] | None
    anchor_text: str | None = Field(max_length=2000)
    quote: str | None = Field(max_length=3000)

    @model_validator(mode="after")
    def consistent(self):
        if self.kind == "absolute" and (self.date is None or any(x is not None for x in (self.amount, self.unit, self.anchor))):
            raise ValueError("absolute_deadline_shape")
        if self.kind == "relative" and (self.date is not None or any(x is None for x in (self.amount, self.unit, self.anchor))):
            raise ValueError("relative_deadline_shape")
        if self.kind == "none" and any(x is not None for x in (self.date, self.amount, self.unit, self.anchor)):
            raise ValueError("absent_deadline_shape")
        return self


class CandidateEvidence(StrictOutput):
    page: int = Field(ge=1)
    quote: str = Field(min_length=15, max_length=3000)


class ObligationCandidate(StrictOutput):
    local_id: str = Field(pattern=r"^o[1-9][0-9]*$", max_length=16)
    action: str = Field(min_length=1, max_length=500)
    description: str | None = Field(max_length=4000)
    conditions: str | None = Field(max_length=2000)
    payment_text: str | None = Field(max_length=2000)
    required_documents: list[str] = Field(max_length=20)
    consequence: str | None = Field(max_length=3000)
    deadline: DeadlineMention
    evidence: list[CandidateEvidence] = Field(min_length=1, max_length=8)
    confidence: Literal["high", "medium", "low"] | None


class Uncertainty(StrictOutput):
    code: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    message: str = Field(min_length=1, max_length=2000)


class RecognizedPage(StrictOutput):
    page: int = Field(ge=1)
    text: str = Field(max_length=30000)
    uncertainties: list[str] = Field(max_length=20)


class TaskCandidate(StrictOutput):
    local_id: str = Field(pattern=r'^t[1-9][0-9]{0,14}$')
    title: str = Field(min_length=1, max_length=500)
    obligation_id: str | None = Field(pattern=r'^o[1-9][0-9]*$')
    depends_on: list[str] = Field(max_length=30)
    priority: Literal['high', 'medium', 'low']

    @model_validator(mode='after')
    def nonempty_title(self):
        if not self.title.strip():
            raise ValueError('empty_task_title')
        return self


class ImportantLocationCandidate(StrictOutput):
    name: str = Field(min_length=1, max_length=500)
    category: Literal["public_office", "court", "school", "hospital", "police", "other"]
    address: str | None = Field(max_length=1000)
    city: str | None = Field(max_length=200)
    country: str | None = Field(max_length=100)
    source_page: int = Field(ge=1)
    source_quote: str = Field(min_length=15, max_length=3000)
    confidence: Literal["high", "medium", "low"] | None


class InterpretationOutput(StrictOutput):
    document_type: Literal["request_for_additional_documents", "decision_notice", "appointment_invitation", "payment_demand", "hearing_notice", "information_only", "other"]
    detected_language: str = Field(min_length=2, max_length=10)
    sender_name: str | None = Field(max_length=500)
    reference_number: str | None = Field(max_length=500)
    letter_date: date | None
    summary: str = Field(min_length=1, max_length=8000)
    obligations: list[ObligationCandidate] = Field(max_length=20)
    uncertainties: list[Uncertainty] = Field(max_length=30)
    page_texts: list[RecognizedPage] = Field(max_length=8)
    tasks: list[TaskCandidate] = Field(default_factory=list, max_length=30)
    important_locations: list[ImportantLocationCandidate] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def page_and_reference_bounds(self, info: ValidationInfo):
        count = info.context["page_count"] if info.context else 0
        ids = [o.local_id for o in self.obligations]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate_obligation_id")
        pages = [p.page for p in self.page_texts]
        if len(set(pages)) != len(pages):
            raise ValueError("duplicate_recognition_page")
        if info.context:
            visual = info.context["visual_pages"]
            if set(pages) != set(visual):
                raise ValueError("recognition_pages_must_match_visual_input")
            if any(e.page > count for o in self.obligations for e in o.evidence):
                raise ValueError("evidence_page_out_of_range")
        if any(len(x) > 500 for o in self.obligations for x in o.required_documents):
            raise ValueError("required_document_too_long")
        if info.context and any(location.source_page > count for location in self.important_locations):
            raise ValueError("location_page_out_of_range")
        return self

    def to_domain(self) -> Interpretation:
        return Interpretation(
            document_type=self.document_type, detected_language=self.detected_language,
            sender_name=self.sender_name, reference_number=self.reference_number,
            letter_date=self.letter_date, summary=self.summary,
            obligations=tuple(o.model_dump(mode="json") for o in self.obligations),
            uncertainties=tuple(u.model_dump() for u in self.uncertainties),
            page_texts=tuple(p.model_dump() for p in self.page_texts),
            tasks=tuple(task.model_dump() for task in self.tasks),
            important_locations=tuple(location.model_dump() for location in self.important_locations),
        )
