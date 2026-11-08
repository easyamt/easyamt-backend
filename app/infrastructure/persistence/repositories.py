"""Synchronous, explicitly owner-scoped SQL; callers may bypass database RLS."""
from datetime import date, timezone
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.domain.entities import Document, DocumentState, OutputLanguage
from app.infrastructure.persistence.models import DocumentRow


def _document(row: DocumentRow) -> Document:
    # PostgreSQL returns aware timestamps. SQLite test adapters return naive UTC.
    def utc(value):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

    return Document(
        id=row.id, user_id=row.user_id, file_sha256=row.file_sha256,
        output_language=OutputLanguage(row.output_language), status=DocumentState(row.status),
        created_at=utc(row.created_at), updated_at=utc(row.updated_at),
        document_type=row.document_type, detected_language=row.detected_language,
        page_count=row.page_count, has_scanned_pages=row.has_scanned_pages,
        letter_date=row.letter_date, receipt_date=row.receipt_date, summary=row.summary,
        warnings=row.warnings, stage=row.current_stage, error_code=row.error_code,
        analyzed_at=utc(row.analyzed_at) if row.analyzed_at else None,
    )


class SqlDocumentRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(
        self, user_id: UUID, *, file_sha256: str,
        output_language: OutputLanguage, receipt_date: date | None,
    ) -> Document:
        row = DocumentRow(
            user_id=user_id, file_sha256=file_sha256,
            output_language=output_language.value, receipt_date=receipt_date,
        )
        self.session.add(row)
        # PostgreSQL INSERT ... RETURNING retrieves defaults without an unscoped read.
        self.session.flush()
        return _document(row)

    def list_for_user(self, user_id: UUID, *, limit: int, offset: int) -> list[Document]:
        statement = (
            select(DocumentRow).where(DocumentRow.user_id == user_id)
            .order_by(DocumentRow.created_at.desc(), DocumentRow.id.desc())
            .limit(limit).offset(offset)
        )
        return [_document(row) for row in self.session.scalars(statement)]

    def get(self, user_id: UUID, document_id: UUID) -> Document | None:
        row = self.session.scalar(select(DocumentRow).where(
            DocumentRow.id == document_id, DocumentRow.user_id == user_id,
        ))
        return _document(row) if row is not None else None

    def delete(self, user_id: UUID, document_id: UUID) -> bool:
        # One scoped DELETE, rather than an unscoped delete after a separate check.
        result = self.session.execute(delete(DocumentRow).where(
            DocumentRow.id == document_id, DocumentRow.user_id == user_id,
        ))
        return result.rowcount == 1
