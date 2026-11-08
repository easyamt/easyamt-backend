"""RFC 9457 mapping with stable codes and no raw JWT/SQL/body diagnostics."""
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.domain.errors import AuthenticationUnavailable, DocumentNotFound, PersistenceUnavailable, Unauthorized
from app.schemas.api import Problem
from app.domain.errors import DocumentNotReady, InvalidAnchors, UploadRejected
from app.domain.errors import TaskConflict, ChatRejected


def install_problem_handlers(api: FastAPI) -> None:
    def response(status: int, code: str, title: str, detail: str, headers=None):
        request_id = "req_" + uuid4().hex
        return JSONResponse(
            status_code=status, media_type="application/problem+json",
            content=Problem(title=title, status=status, code=code, detail=detail, request_id=request_id).model_dump(),
            headers={"X-Request-ID": request_id, **(headers or {})},
        )

    @api.exception_handler(ChatRejected)
    async def chat_rejected(request: Request, exc: ChatRejected):
        detail = {'validation_error': 'The chat request exceeds its configured limits.',
                  'quota_exceeded': 'The daily chat limit has been reached.',
                  'llm_unavailable': 'The chat provider is temporarily unavailable.',
                  'llm_invalid_output': 'The chat provider returned an invalid response.'}[exc.code]
        return response(exc.status, exc.code, 'Chat request rejected', detail)

    @api.exception_handler(Unauthorized)
    async def unauthorized(request: Request, exc: Unauthorized):
        return response(401, "unauthorized", "Unauthorized", "A valid Supabase access token is required.", {"WWW-Authenticate": "Bearer"})

    @api.exception_handler(AuthenticationUnavailable)
    async def auth_unavailable(request: Request, exc: AuthenticationUnavailable):
        return response(503, "authentication_unavailable", "Authentication unavailable", "Token verification is temporarily unavailable.", {"Retry-After": "5"})

    @api.exception_handler(PersistenceUnavailable)
    async def persistence_unavailable(request: Request, exc: PersistenceUnavailable):
        return response(503, "database_unavailable", "Database unavailable", "The document store is temporarily unavailable.", {"Retry-After": "5"})

    @api.exception_handler(DocumentNotFound)
    async def not_found(request: Request, exc: DocumentNotFound):
        return response(404, "not_found", "Document not found", "The document was not found.")

    @api.exception_handler(RequestValidationError)
    @api.exception_handler(InvalidAnchors)
    async def invalid_request(request: Request, exc: RequestValidationError):
        return response(422, "validation_error", "Invalid request", "The request does not match the documented schema.")

    @api.exception_handler(UploadRejected)
    async def upload_rejected(request: Request, exc: UploadRejected):
        messages = {
            'invalid_file': 'Provide a valid, readable PDF using the documented multipart contract.',
            'file_too_large': 'The PDF exceeds the configured size limit.',
            'too_many_pages': 'The PDF exceeds the configured page limit.',
            'encrypted_pdf': 'Encrypted or password-protected PDFs are not supported.',
            'document_too_complex': 'The PDF exceeds safe text or rendering limits.',
            'validation_error': 'The multipart request does not match the documented schema.',
            'service_busy': 'The analysis capacity is currently full.',
            'quota_exceeded': 'The configured daily analysis limit has been reached.',
        }
        return response(exc.status, exc.code, 'Upload rejected', messages[exc.code],
                        {'Retry-After': '5'} if exc.status == 503 else None)

    @api.exception_handler(DocumentNotReady)
    async def not_ready(request: Request, exc: DocumentNotReady):
        return response(409, 'document_not_ready', 'Analysis not ready', 'Check the document status before requesting its candidate interpretation.')

    @api.exception_handler(TaskConflict)
    async def task_conflict(request: Request, exc: TaskConflict):
        detail = {'task_blocked':'Complete prerequisite tasks first.',
                  'task_has_completed_dependents':'Reopen completed dependent tasks first.',
                  'task_graph_invalid':'The saved task dependencies require repair before recalculation.'}[exc.code]
        return response(409, exc.code, 'Task state conflict', detail)


def problem_responses(*statuses: int) -> dict:
    return {status: {"content": {"application/problem+json": {"schema": Problem.model_json_schema()}}} for status in statuses}
