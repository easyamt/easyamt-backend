"""ADR-006 in-process execution; adapters own PDF, SDK and database details."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import logging
from threading import BoundedSemaphore
import time
from uuid import UUID

from app.domain.entities import OutputLanguage, ProcessingLimits
from app.domain.errors import DocumentNotFound, PersistenceUnavailable, ProcessingError, UploadRejected
from app.domain.ports import DocumentStore, Geocoder, LLMProvider, PdfReader
from app.application.stages.interpret import unified_pages
from app.application.stages.validate import validate_interpretation
from app.application.stages.plan import plan_interpretation

logger = logging.getLogger(__name__)


class Pipeline:
    def __init__(self, store: DocumentStore, reader: PdfReader, provider: LLMProvider,
                 limits: ProcessingLimits, *, geocoder: Geocoder | None = None, clock=time.monotonic, evidence_threshold=90):
        self.store, self.reader, self.provider, self.limits, self.geocoder = store, reader, provider, limits, geocoder
        self.slots = BoundedSemaphore(limits.concurrent_jobs)
        self.clock = clock
        self.evidence_threshold = evidence_threshold

    def submit(self, user_id: UUID, data: bytes, language: OutputLanguage, receipt_date: date | None):
        if not self.slots.acquire(blocking=False):
            raise UploadRejected('service_busy', 503)
        try:
            if len(data) > self.limits.max_bytes:
                raise UploadRejected('file_too_large', 413)
            pages = self.reader.inspect(data)
            digest = hashlib.sha256(data).hexdigest()
            with self.store.documents() as repository:
                return repository.create_upload(user_id, file_sha256=digest, output_language=language,
                                                receipt_date=receipt_date, pages=pages, limits=self.limits)
        except Exception:
            self.slots.release()
            raise

    def run(self, user_id: UUID, document_id: UUID, data: bytes):
        deadline = self.clock() + self.limits.stale_seconds
        try:
            with self.store.documents() as repository:
                if not repository.claim(user_id, document_id):
                    return
                document = repository.get(user_id, document_id)
            self._stage(user_id, document_id, 'extracting', deadline)
            prepared = self.reader.extract(data)
            self._stage(user_id, document_id, 'interpreting', deadline)
            result = self.provider.interpret(prepared, document.output_language, deadline=deadline)
            self._stage(user_id, document_id, 'validating', deadline)
            result = validate_interpretation(prepared, result, receipt_date=document.receipt_date, threshold=self.evidence_threshold)
            result = self._geocode_locations(result, deadline)
            prepared = unified_pages(prepared, result)
            self._stage(user_id, document_id, 'planning', deadline)
            result = plan_interpretation(result)
            self._stage(user_id, document_id, 'persisting', deadline)
            try:
                with self.store.documents() as repository:
                    repository.complete(user_id, document_id, prepared, result)
            except PersistenceUnavailable:
                raise ProcessingError('persist_failed') from None
        except DocumentNotFound:
            pass  # Owner deleted the row; never recreate it or attach results elsewhere.
        except ProcessingError as exc:
            self._fail(user_id, document_id, exc.code)
        except Exception:
            self._fail(user_id, document_id, 'internal_error')
        finally:
            self.slots.release()

    def _geocode_locations(self, result, deadline):
        if self.geocoder is None:
            return result
        locations = []
        for location in result.important_locations:
            try:
                locations.append({**location, **self.geocoder.geocode(location, deadline=deadline)})
            except Exception:
                logger.warning('location_geocoding_failed', exc_info=True)
                locations.append({**location, 'geocoding_status': 'unavailable', 'coordinates': None, 'normalized_address': None})
        from dataclasses import replace
        return replace(result, important_locations=tuple(locations))

    def _stage(self, user_id, document_id, stage, deadline):
        if self.clock() >= deadline:
            raise ProcessingError('analysis_timeout')
        with self.store.documents() as repository:
            if not repository.set_stage(user_id, document_id, stage):
                raise DocumentNotFound

    def _fail(self, user_id, document_id, code):
        try:
            with self.store.documents() as repository:
                repository.fail(user_id, document_id, code)
        except Exception:
            logger.error('pipeline_failure_record_unavailable document_id=%s code=%s', document_id, code)

    def status(self, user_id: UUID, document_id: UUID):
        before = datetime.now(timezone.utc) - timedelta(seconds=self.limits.stale_seconds)
        with self.store.documents() as repository:
            repository.expire_stale(user_id, document_id, before)
            document = repository.get(user_id, document_id)
            if document is None:
                raise DocumentNotFound
            return document
