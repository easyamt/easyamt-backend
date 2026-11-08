"""Authenticated metadata records; analysis/upload endpoints are deferred."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response, status

from app.api.deps import CurrentUser, document_transaction
from app.api.problems import problem_responses
from app.application.use_cases import DocumentUseCases
from app.domain.entities import OutputLanguage
from app.schemas.api import DocumentCreate, DocumentOut

router = APIRouter(prefix="/v1/documents", tags=["documents"], responses=problem_responses(401, 422, 503))


def _use_cases(request: Request, repository) -> DocumentUseCases:
    return DocumentUseCases(repository, OutputLanguage(request.app.state.settings.default_output_language))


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


@router.get("/{document_id}", response_model=DocumentOut, responses=problem_responses(404))
def get_document(document_id: UUID, request: Request, user: CurrentUser):
    with document_transaction(request) as repository:
        return _use_cases(request, repository).get(user.id, document_id)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT, responses=problem_responses(404))
def delete_document(document_id: UUID, request: Request, user: CurrentUser):
    with document_transaction(request) as repository:
        _use_cases(request, repository).delete(user.id, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
