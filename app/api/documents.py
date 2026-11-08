"""Compatible metadata CRUD plus authenticated PDF submission and candidate reads."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Query, Request, Response, status
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, document_transaction
from app.api.problems import problem_responses
from app.application.use_cases import DocumentUseCases
from app.domain.entities import OutputLanguage
from app.schemas.api import DocumentCreate, DocumentOut
from app.schemas.api import DocumentAnalysisOut, UploadOptions
from app.schemas.api import AnchorUpdate, DocumentDetailOut
from app.domain.errors import UploadRejected

router = APIRouter(prefix="/v1/documents", tags=["documents"], responses=problem_responses(401, 422, 503))


def _use_cases(request: Request, repository) -> DocumentUseCases:
    settings = request.app.state.settings
    return DocumentUseCases(repository, OutputLanguage(settings.default_output_language), app_timezone=settings.app_timezone)


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED,
             summary="Create a document metadata record (no analysis)")
def create_document(body: DocumentCreate, request: Request, response: Response, user: CurrentUser):
    with document_transaction(request) as repository:
        document = _use_cases(request, repository).create(user.id, **body.model_dump())
    response.headers["Location"] = str(request.url_for("get_document", document_id=document.id))
    return document


@router.get("", response_model=list[DocumentOut], summary="List the authenticated user's documents")
def list_documents(
    request: Request, user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    with document_transaction(request) as repository:
        return _use_cases(request, repository).list_for_user(user.id, limit=limit, offset=offset)


@router.post('/upload', response_model=DocumentOut, status_code=202,
             responses=problem_responses(400, 413, 415, 429),
             summary='Submit a PDF for interpretation, digital evidence matching and deadline resolution',
             openapi_extra={'requestBody': {'required': True, 'content': {'multipart/form-data': {'schema': {
                 'type': 'object', 'required': ['file'], 'additionalProperties': False,
                 'properties': {'file': {'type': 'string', 'format': 'binary'},
                     'output_language': {'type': 'string', 'enum': ['en', 'de', 'es']},
                     'receipt_date': {'type': 'string', 'format': 'date'}},
             }}}}})
async def upload_document(request: Request, response: Response, background_tasks: BackgroundTasks, user: CurrentUser):
    maximum = request.app.state.settings.max_upload_bytes
    # Authenticate before reading multipart. Do not use a disk-spooling UploadFile.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > maximum + 65536:
            raise UploadRejected('file_too_large', 413)
        body.extend(chunk)
    data, fields = request.app.state.parse_upload(request.headers.get('content-type', ''), bytes(body), maximum)
    del body
    try:
        options = UploadOptions.model_validate(fields)
    except ValidationError:
        raise UploadRejected('validation_error') from None
    language = options.output_language or OutputLanguage(request.app.state.settings.default_output_language)
    pipeline = request.app.state.pipeline
    document = await run_in_threadpool(pipeline.submit, user.id, data, language, options.receipt_date)
    background_tasks.add_task(pipeline.run, user.id, document.id, data)
    response.headers['Location'] = str(request.url_for('document_status', document_id=document.id))
    return document


@router.get('/{document_id}/status', response_model=DocumentOut, responses=problem_responses(404))
def document_status(document_id: UUID, request: Request, user: CurrentUser):
    return request.app.state.pipeline.status(user.id, document_id)


@router.get('/{document_id}/analysis', response_model=DocumentAnalysisOut, responses=problem_responses(404, 409))
def document_analysis(document_id: UUID, request: Request, user: CurrentUser):
    request.app.state.pipeline.status(user.id, document_id)
    with document_transaction(request) as repository:
        return _use_cases(request, repository).analysis(user.id, document_id)


@router.patch('/{document_id}/anchors', response_model=DocumentDetailOut, responses=problem_responses(404, 409),
              summary='Update receipt date or supply a missing letter date; recompute deadlines without inference')
def update_document_anchors(document_id: UUID, body: AnchorUpdate, request: Request, user: CurrentUser):
    with document_transaction(request) as repository:
        analysis = _use_cases(request, repository).set_anchors(user.id, document_id, body.model_dump(exclude_unset=True))
        return {**DocumentOut.model_validate(analysis.document).model_dump(), 'obligations': analysis.obligations, 'tasks': analysis.tasks, 'important_locations': analysis.important_locations}


@router.get("/{document_id}", response_model=DocumentDetailOut | DocumentOut, responses=problem_responses(404))
def get_document(document_id: UUID, request: Request, user: CurrentUser):
    with document_transaction(request) as repository:
        use_cases = _use_cases(request, repository)
        document = use_cases.get(user.id, document_id)
        if document.status == 'completed':
            analysis = use_cases.analysis(user.id, document_id)
            return {**DocumentOut.model_validate(document).model_dump(), 'obligations': analysis.obligations, 'tasks': analysis.tasks, 'important_locations': analysis.important_locations}
        return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT, responses=problem_responses(404))
def delete_document(document_id: UUID, request: Request, user: CurrentUser):
    with document_transaction(request) as repository:
        _use_cases(request, repository).delete(user.id, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
