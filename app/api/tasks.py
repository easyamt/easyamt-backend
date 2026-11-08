"""Owner-scoped checklist state updates; all other fields are read-only."""
from uuid import UUID

from fastapi import APIRouter, Request

from app.api.deps import CurrentUser, document_transaction
from app.api.problems import problem_responses
from app.application.use_cases import DocumentUseCases
from app.domain.entities import OutputLanguage
from app.schemas.api import TaskOut, TaskUpdate

router = APIRouter(prefix='/v1/tasks', tags=['tasks'], responses=problem_responses(401, 404, 409, 422, 503))


@router.patch('/{task_id}', response_model=TaskOut)
def update_task(task_id: UUID, body: TaskUpdate, request: Request, user: CurrentUser):
    with document_transaction(request) as repository:
        use_cases = DocumentUseCases(repository, OutputLanguage(request.app.state.settings.default_output_language))
        return use_cases.update_task(user.id, task_id, body.status)
