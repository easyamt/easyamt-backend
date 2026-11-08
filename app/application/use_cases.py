"""Phase-one document records. No PDF processing or job is scheduled here."""
from dataclasses import replace
from datetime import date, datetime, timezone
from uuid import UUID

from app.domain.entities import Document, OutputLanguage
from app.domain.errors import DocumentNotFound
from app.domain.ports import DocumentRepository
from app.domain.deadline_resolver import is_overdue


class DocumentUseCases:
    def __init__(self, repository: DocumentRepository, default_language: OutputLanguage,
                 *, app_timezone='Europe/Berlin', now=lambda: datetime.now(timezone.utc)):
        self.repository = repository
        self.default_language = default_language
        self.app_timezone, self.now = app_timezone, now

    def create(
        self, user_id: UUID, *, file_sha256: str,
        output_language: OutputLanguage | None = None, receipt_date: date | None = None,
    ) -> Document:
        return self.repository.create(
            user_id, file_sha256=file_sha256,
            output_language=output_language or self.default_language,
            receipt_date=receipt_date,
        )

    def list_for_user(self, user_id: UUID, *, limit: int, offset: int) -> list[Document]:
        return self.repository.list_for_user(user_id, limit=limit, offset=offset)

    def get(self, user_id: UUID, document_id: UUID) -> Document:
        document = self.repository.get(user_id, document_id)
        if document is None:
            raise DocumentNotFound
        return document

    def delete(self, user_id: UUID, document_id: UUID) -> None:
        if not self.repository.delete(user_id, document_id):
            raise DocumentNotFound

    def analysis(self, user_id: UUID, document_id: UUID):
        analysis = self.repository.analysis(user_id, document_id)
        instant = self.now()
        items = tuple(dict(item, deadline=dict(item['deadline'], overdue=is_overdue(
            item['deadline']['due_date'], self.app_timezone, now=instant))) for item in analysis.obligations)
        return replace(analysis, obligations=items)

    def set_anchors(self, user_id: UUID, document_id: UUID, changes: dict):
        self.repository.set_anchors(user_id, document_id, changes)
        return self.analysis(user_id, document_id)
