"""RFC 9457 mapping with stable codes and no raw JWT/SQL/body diagnostics."""
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.domain.errors import AuthenticationUnavailable, DocumentNotFound, PersistenceUnavailable, Unauthorized
from app.schemas.api import Problem


def install_problem_handlers(api: FastAPI) -> None:
    def response(status: int, code: str, title: str, detail: str, headers=None):
        request_id = "req_" + uuid4().hex
        return JSONResponse(
            status_code=status, media_type="application/problem+json",
            content=Problem(title=title, status=status, code=code, detail=detail, request_id=request_id).model_dump(),
            headers={"X-Request-ID": request_id, **(headers or {})},
        )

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
    async def invalid_request(request: Request, exc: RequestValidationError):
        return response(422, "validation_error", "Invalid request", "The request does not match the documented schema.")


def problem_responses(*statuses: int) -> dict:
    return {status: {"content": {"application/problem+json": {"schema": Problem.model_json_schema()}}} for status in statuses}
