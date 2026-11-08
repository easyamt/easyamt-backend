"""Ports implemented by infrastructure. Ownership is mandatory on every operation."""
from datetime import date
from typing import Protocol
from uuid import UUID

from app.domain.entities import AuthenticatedUser, Document, OutputLanguage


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
