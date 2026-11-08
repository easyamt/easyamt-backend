"""Phase-one document records. No PDF processing or job is scheduled here."""
from dataclasses import replace
from datetime import date, datetime, timezone
from uuid import UUID

from app.domain.entities import Document, OutputLanguage
from app.domain.errors import DocumentNotFound
from app.domain.ports import DocumentRepository
from app.domain.deadline_resolver import is_overdue
from app.domain.task_planner import task_blockers, completed_dependents
from app.domain.errors import TaskConflict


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
        return replace(analysis, obligations=items, tasks=task_blockers(analysis.tasks))

    def set_anchors(self, user_id: UUID, document_id: UUID, changes: dict):
        self.repository.set_anchors(user_id, document_id, changes)
        return self.analysis(user_id, document_id)

    def update_task(self, user_id: UUID, task_id: UUID, status: str):
        document_id = self.repository.task_document(user_id, task_id)
        if document_id is None:
            raise DocumentNotFound
        self.repository.lock_task_document(user_id, document_id)
        tasks = task_blockers(self.repository.checklist(user_id, document_id))
        task = next((item for item in tasks if item['id'] == task_id), None)
        if task is None:
            raise DocumentNotFound
        if status != task['status']:
            if status == 'done' and task['blocked']:
                raise TaskConflict('task_blocked')
            if status == 'todo' and completed_dependents(tasks, task_id):
                raise TaskConflict('task_has_completed_dependents')
        self.repository.set_task_status(user_id, document_id, task_id, status)
        return next(item for item in task_blockers(self.repository.checklist(user_id, document_id)) if item['id'] == task_id)
