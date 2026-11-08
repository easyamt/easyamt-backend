"""Synchronous, explicitly owner-scoped SQL; callers may bypass database RLS."""
from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy import delete, select, update, func, text
from sqlalchemy.orm import Session

from app.domain.entities import Document, DocumentState, OutputLanguage
from app.infrastructure.persistence.models import DocumentRow, DocumentLocationRow, ObligationRow, EvidenceRow, TaskRow, TaskDependencyRow
from app.domain.entities import Analysis
from app.domain.errors import DocumentNotFound, DocumentNotReady, InvalidAnchors, TaskConflict, UploadRejected
from app.domain.deadline_resolver import resolve_deadline
from app.domain.task_planner import PlannedTask, schedule_tasks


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
        self.session.execute(delete(DocumentLocationRow).where(DocumentLocationRow.document_id == document_id, DocumentLocationRow.user_id == user_id))
        # One scoped DELETE, rather than an unscoped delete after a separate check.
        self.session.execute(delete(TaskDependencyRow).where(TaskDependencyRow.document_id == document_id, TaskDependencyRow.user_id == user_id))
        self.session.execute(delete(TaskRow).where(TaskRow.document_id == document_id, TaskRow.user_id == user_id))
        result = self.session.execute(delete(DocumentRow).where(
            DocumentRow.id == document_id, DocumentRow.user_id == user_id,
        ))
        return result.rowcount == 1

    def create_upload(self, user_id, *, file_sha256, output_language, receipt_date, pages, limits):
        # Serialize count+insert across PostgreSQL processes without a new quota table.
        if self.session.bind.dialect.name == 'postgresql':
            self.session.execute(text('SELECT pg_advisory_xact_lock(1480916271)'))
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        per_user = self.session.scalar(select(func.count()).select_from(DocumentRow).where(DocumentRow.user_id == user_id, DocumentRow.created_at >= today))
        # This intentional aggregate discloses no other user's records (ADR-015).
        global_count = self.session.scalar(select(func.count()).select_from(DocumentRow).where(DocumentRow.created_at >= today))
        if per_user >= limits.per_user_daily or global_count >= limits.global_daily:
            raise UploadRejected('quota_exceeded', 429)
        document = self.create(user_id, file_sha256=file_sha256, output_language=output_language, receipt_date=receipt_date)
        self.session.execute(update(DocumentRow).where(DocumentRow.id == document.id, DocumentRow.user_id == user_id).values(
            current_stage='inspecting', page_count=len(pages), has_scanned_pages=any(p.needs_visual for p in pages),
            warnings=[{'code': 'analysis_pending', 'message': 'Candidate interpretation has not completed.'}],
        ))
        return self.get(user_id, document.id)

    def claim(self, user_id, document_id):
        return self.session.execute(update(DocumentRow).where(
            DocumentRow.id == document_id, DocumentRow.user_id == user_id,
            DocumentRow.status == 'queued', DocumentRow.current_stage == 'inspecting',
        ).values(status='processing', updated_at=datetime.now(timezone.utc))).rowcount == 1

    def set_stage(self, user_id, document_id, stage):
        return self.session.execute(update(DocumentRow).where(
            DocumentRow.id == document_id, DocumentRow.user_id == user_id, DocumentRow.status == 'processing',
        ).values(current_stage=stage, updated_at=datetime.now(timezone.utc))).rowcount == 1

    def complete(self, user_id, document_id, prepared, result):
        row = self.session.scalar(select(DocumentRow).where(
            DocumentRow.id == document_id, DocumentRow.user_id == user_id,
            DocumentRow.status == 'processing',
        ).with_for_update())
        if row is None:
            return False
        # One transaction, guarded by document state: repeating complete cannot
        # create duplicate obligations/tasks/dependencies after completion.
        obligation_ids = {}
        for position, obligation in enumerate(result.obligations):
            deadline = obligation['deadline']
            candidate = ObligationRow(
                user_id=user_id, document_id=document_id, local_key=obligation['local_id'],
                title=obligation['action'], description=obligation['description'],
                consequence=obligation['consequence'], required_documents=obligation['required_documents'],
                deadline_type=None if deadline['kind'] == 'none' else deadline['kind'],
                deadline_date=date.fromisoformat(deadline['date']) if deadline['date'] else None,
                deadline_amount=deadline['amount'], deadline_unit=deadline['unit'], deadline_anchor=deadline['anchor'],
                deadline_anchor_text=deadline['anchor_text'], deadline_quote=deadline['quote'],
                deadline_status=deadline['status'], deadline_anchor_date=deadline['anchor_date'],
                due_date=deadline['due_date'], verification=obligation['verification'], confidence=None, sort_order=position,
            )
            self.session.add(candidate)
            self.session.flush()  # Parent exists before composite child FKs.
            obligation_ids[obligation['local_id']] = candidate.id
            for evidence in obligation['evidence']:
                self.session.add(EvidenceRow(
                    document_id=document_id, obligation_id=candidate.id, user_id=user_id,
                    quote=evidence['quote'], page_number=evidence['page'], verification_status=evidence['verification'],
                    match_score=round(evidence['match_score'] / 100, 4) if evidence['match_score'] is not None else None,
                    bounding_boxes=evidence['boxes'],
                ))
        for position, location in enumerate(result.important_locations):
            coordinates = location.get('coordinates') or {}
            self.session.add(DocumentLocationRow(
                user_id=user_id, document_id=document_id, name=location['name'],
                category=location['category'], address=location.get('address'),
                city=location.get('city'), country=location.get('country'),
                source_page=location.get('source_page'), source_quote=location.get('source_quote'),
                confidence=location.get('confidence'), geocoding_status=location.get('geocoding_status', 'unavailable'),
                normalized_address=location.get('normalized_address'),
                latitude=coordinates.get('latitude'), longitude=coordinates.get('longitude'),
                sort_order=position,
            ))
        task_ids, task_rows = {}, []
        for task in result.task_plan.tasks:
            task_row = TaskRow(user_id=user_id, document_id=document_id,
                obligation_id=obligation_ids[task.obligation_id], title=task.title, description=task.description,
                priority=task.priority, due_date=task.due_date, sort_order=task.position, is_completed=False)
            self.session.add(task_row)
            self.session.flush()
            task_ids[task.local_id] = task_row.id
            task_rows.append({'id': str(task_row.id), 'local_id': task.local_id, 'original_index': task.original_index})
        for task in result.task_plan.tasks:
            for dependency in task.depends_on:
                self.session.add(TaskDependencyRow(user_id=user_id, document_id=document_id,
                    task_id=task_ids[task.local_id], depends_on_task_id=task_ids[dependency]))
        metadata = {
            'code': 'interpretation_metadata', 'sender_name': result.sender_name, 'reference_number': result.reference_number,
            'page_sources': [{'page': p.info.number, 'source': p.info.source, 'warnings': list(p.info.warnings)} for p in prepared.pages],
            'obligation_attributes': [{'local_id': o['local_id'], 'conditions': o['conditions'], 'payment_text': o['payment_text'], 'confidence_label': o['confidence']} for o in result.obligations],
            'recognition_uncertainties': [{'page': p['page'], 'uncertainties': p['uncertainties']} for p in result.page_texts],
        }
        row.document_type, row.detected_language = result.document_type, result.detected_language
        row.letter_date, row.summary = result.letter_date, result.summary
        row.warnings = [
            {'code': 'unverified_analysis', 'message': 'Candidate interpretation; matching a quote does not verify its meaning or legal accuracy.'},
            metadata, *result.uncertainties, *result.validation_warnings, *result.task_plan.warnings,
            {'code': 'task_planning_metadata', 'tasks': task_rows},
        ]
        row.status, row.current_stage, row.error_code = 'completed', None, None
        row.analyzed_at = row.updated_at = datetime.now(timezone.utc)
        self.session.flush()
        return True

    def fail(self, user_id, document_id, code):
        self.session.execute(update(DocumentRow).where(
            DocumentRow.id == document_id, DocumentRow.user_id == user_id,
            DocumentRow.status.in_(('queued', 'processing')),
        ).values(status='failed', current_stage=None, error_code=code, updated_at=datetime.now(timezone.utc)))

    def expire_stale(self, user_id, document_id, before):
        self.session.execute(update(DocumentRow).where(
            DocumentRow.id == document_id, DocumentRow.user_id == user_id,
            DocumentRow.status.in_(('queued', 'processing')), DocumentRow.current_stage.is_not(None),
            DocumentRow.updated_at < before,
        ).values(status='failed', current_stage=None, error_code='analysis_timeout', updated_at=datetime.now(timezone.utc)))

    def analysis(self, user_id, document_id):
        document = self.get(user_id, document_id)
        if document is None:
            raise DocumentNotFound
        if document.status != DocumentState.COMPLETED:
            raise DocumentNotReady
        rows = self.session.scalars(select(ObligationRow).where(
            ObligationRow.document_id == document_id, ObligationRow.user_id == user_id,
        ).order_by(ObligationRow.sort_order, ObligationRow.id)).all()
        metadata = next((w for w in document.warnings if isinstance(w, dict) and w.get('code') == 'interpretation_metadata'), {})
        attributes = {o['local_id']: o for o in metadata.get('obligation_attributes', [])}
        items = []
        for row in rows:
            evidence = self.session.scalars(select(EvidenceRow).where(
                EvidenceRow.user_id == user_id, EvidenceRow.document_id == document_id,
                EvidenceRow.obligation_id == row.id,
            ).order_by(EvidenceRow.page_number, EvidenceRow.id)).all()
            items.append({
                'id': row.id, 'local_id': row.local_key, 'action': row.title, 'description': row.description,
                'required_documents': row.required_documents, 'consequence': row.consequence,
                'conditions': attributes.get(row.local_key, {}).get('conditions'),
                'payment_text': attributes.get(row.local_key, {}).get('payment_text'),
                'confidence_label': attributes.get(row.local_key, {}).get('confidence_label'),
                'deadline': {'kind': row.deadline_type or 'none', 'date': row.deadline_date,
                    'amount': row.deadline_amount, 'unit': row.deadline_unit, 'anchor': row.deadline_anchor,
                    'anchor_text': row.deadline_anchor_text, 'quote': row.deadline_quote,
                    'status': row.deadline_status, 'due_date': row.due_date},
                'verification': row.verification,
                'evidence': [{'id': e.id, 'page': e.page_number, 'quote': e.quote, 'verification': e.verification_status,
                              'match_score': float(e.match_score) * 100 if e.match_score is not None else None,
                              'boxes': e.bounding_boxes} for e in evidence],
            })
        location_rows = self.session.scalars(select(DocumentLocationRow).where(
            DocumentLocationRow.document_id == document_id, DocumentLocationRow.user_id == user_id,
        ).order_by(DocumentLocationRow.sort_order, DocumentLocationRow.id)).all()
        locations = tuple({
            'id': row.id, 'name': row.name, 'category': row.category,
            'address': row.address, 'city': row.city, 'country': row.country,
            'source_page': row.source_page, 'source_quote': row.source_quote,
            'confidence': row.confidence, 'geocoding_status': row.geocoding_status,
            'normalized_address': row.normalized_address,
            'coordinates': {'latitude': float(row.latitude), 'longitude': float(row.longitude)}
                if row.latitude is not None and row.longitude is not None else None,
        } for row in location_rows)
        return Analysis(document, tuple(items), tasks=self.checklist(user_id, document_id), important_locations=locations)

    def checklist(self, user_id, document_id):
        rows = self.session.scalars(select(TaskRow).where(
            TaskRow.user_id == user_id, TaskRow.document_id == document_id,
        ).order_by(TaskRow.sort_order, TaskRow.id)).all()
        edges = self.session.scalars(select(TaskDependencyRow).where(
            TaskDependencyRow.user_id == user_id, TaskDependencyRow.document_id == document_id,
        )).all()
        dependencies = {row.id: [] for row in rows}
        for edge in edges:
            dependencies[edge.task_id].append(edge.depends_on_task_id)
        return tuple({'id': row.id, 'obligation_id': row.obligation_id, 'title': row.title,
            'description': row.description, 'priority': row.priority, 'due_date': row.due_date,
            'position': row.sort_order, 'status': 'done' if row.is_completed else 'todo',
            'completed_at': row.completed_at, 'depends_on': sorted(dependencies[row.id], key=str)} for row in rows)

    def task_document(self, user_id, task_id):
        return self.session.scalar(select(TaskRow.document_id).where(TaskRow.id == task_id, TaskRow.user_id == user_id))

    def lock_task_document(self, user_id, document_id):
        row = self.session.scalar(select(DocumentRow).where(
            DocumentRow.id == document_id, DocumentRow.user_id == user_id,
        ).with_for_update())
        if row is None:
            raise DocumentNotFound
        if row.status != 'completed':
            raise DocumentNotReady

    def set_task_status(self, user_id, document_id, task_id, status):
        row = self.session.scalar(select(TaskRow).where(TaskRow.id == task_id,
            TaskRow.user_id == user_id, TaskRow.document_id == document_id))
        if row is None:
            raise DocumentNotFound
        completed = status == 'done'
        if row.is_completed != completed:
            row.is_completed = completed
            row.completed_at = datetime.now(timezone.utc) if completed else None
            row.updated_at = datetime.now(timezone.utc)
        self.session.flush()

    def _reschedule_tasks(self, user_id, document):
        rows = self.session.scalars(select(TaskRow).where(TaskRow.user_id == user_id,
            TaskRow.document_id == document.id).order_by(TaskRow.sort_order, TaskRow.id)).all()
        obligations = self.session.scalars(select(ObligationRow).where(ObligationRow.user_id == user_id,
            ObligationRow.document_id == document.id)).all()
        dates = {row.id: row.due_date if row.deadline_status == 'resolved' else None for row in obligations}
        metadata = next((w for w in document.warnings if isinstance(w, dict) and w.get('code') == 'task_planning_metadata'), {})
        original = {item['id']: item['original_index'] for item in metadata.get('tasks', [])}
        dependencies = {item['id']: item['depends_on'] for item in self.checklist(user_id, document.id)}
        plan = schedule_tasks(tuple(PlannedTask(str(row.id), row.title,
            str(row.obligation_id) if row.obligation_id else None, row.priority,
            original.get(str(row.id), index), dates.get(row.obligation_id),
            depends_on=tuple(str(dep) for dep in dependencies[row.id])) for index, row in enumerate(rows)))
        if plan.warnings:
            # Recalculation may update dates/order, never silently edit an already
            # persisted graph. Invalid legacy edges require explicit repair.
            raise TaskConflict('task_graph_invalid')
        by_id = {str(row.id): row for row in rows}
        for task in plan.tasks:
            row = by_id[task.local_id]
            row.due_date, row.sort_order = task.due_date, task.position

    def set_anchors(self, user_id, document_id, changes):
        row = self.session.scalar(select(DocumentRow).where(
            DocumentRow.id == document_id, DocumentRow.user_id == user_id,
        ).with_for_update())
        if row is None:
            raise DocumentNotFound
        if row.status != 'completed':
            raise DocumentNotReady
        if 'letter_date' in changes and row.letter_date is not None and changes['letter_date'] != row.letter_date:
            raise InvalidAnchors
        for field, value in changes.items():
            setattr(row, field, value)
        changed_anchors = {'receipt' if field == 'receipt_date' else field for field in changes}
        obligations = self.session.scalars(select(ObligationRow).where(
            ObligationRow.user_id == user_id, ObligationRow.document_id == document_id,
            ObligationRow.deadline_type == 'relative', ObligationRow.deadline_anchor.in_(changed_anchors),
        ).with_for_update()).all()
        affected = {item.local_key for item in obligations}
        warnings = [warning for warning in row.warnings if not (
            isinstance(warning, dict) and warning.get('source') == 'deadline_resolver' and warning.get('ref') in affected
        )]
        for item in obligations:
            result = resolve_deadline({'kind': item.deadline_type, 'amount': item.deadline_amount,
                'unit': item.deadline_unit, 'anchor': item.deadline_anchor},
                receipt_date=row.receipt_date, letter_date=row.letter_date)
            item.deadline_status, item.due_date, item.deadline_anchor_date = result.status, result.due_date, result.anchor_date
            item.updated_at = datetime.now(timezone.utc)
            warnings.extend({'code': code, 'ref': item.local_key, 'source': 'deadline_resolver'} for code in result.warnings)
        row.warnings = warnings
        row.updated_at = datetime.now(timezone.utc)
        self.session.flush()
        self._reschedule_tasks(user_id, row)
        self.session.flush()
