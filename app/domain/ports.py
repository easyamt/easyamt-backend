"""Ports implemented by infrastructure. Ownership is mandatory on every operation."""
from datetime import date
from typing import Protocol
from uuid import UUID

from app.domain.entities import AuthenticatedUser, Document, OutputLanguage
from app.domain.entities import Analysis, Interpretation, PageInfo, PreparedDocument, ProcessingLimits
from contextlib import AbstractContextManager
from datetime import datetime


class TokenVerifier(Protocol):
    def verify(self, token: str) -> AuthenticatedUser: ...


class DocumentRepository(Protocol):
    def create(
        self, user_id: UUID, *, file_sha256: str,
        output_language: OutputLanguage, receipt_date: date | None,
    ) -> Document: ...

    def list_for_user(self, user_id: UUID, *, limit: int, offset: int) -> list[Document]: ...

    def get(self, user_id: UUID, document_id: UUID) -> Document | None: ...

    def delete(self, user_id: UUID, document_id: UUID) -> bool: ...

    def create_upload(self, user_id: UUID, *, file_sha256: str, output_language: OutputLanguage,
                      receipt_date: date | None, pages: tuple[PageInfo, ...], limits: ProcessingLimits) -> Document: ...

    def claim(self, user_id: UUID, document_id: UUID) -> bool: ...

    def set_stage(self, user_id: UUID, document_id: UUID, stage: str) -> bool: ...

    def complete(self, user_id: UUID, document_id: UUID, prepared: PreparedDocument, result: Interpretation) -> bool: ...

    def fail(self, user_id: UUID, document_id: UUID, code: str) -> None: ...

    def expire_stale(self, user_id: UUID, document_id: UUID, before: datetime) -> None: ...

    def analysis(self, user_id: UUID, document_id: UUID) -> Analysis: ...


class DocumentStore(Protocol):
    def documents(self) -> AbstractContextManager[DocumentRepository]: ...


class PdfReader(Protocol):
    def inspect(self, data: bytes) -> tuple[PageInfo, ...]: ...
    def extract(self, data: bytes) -> PreparedDocument: ...


class LLMProvider(Protocol):
    def interpret(self, document: PreparedDocument, language: OutputLanguage, *, deadline: float) -> Interpretation: ...
