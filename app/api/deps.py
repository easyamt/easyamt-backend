"""HTTP dependencies; infrastructure is wired by the application factory."""
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.domain.entities import AuthenticatedUser
from app.domain.errors import AuthenticationUnavailable, Unauthorized

bearer = HTTPBearer(auto_error=False)


def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise Unauthorized
    verifier = request.app.state.token_verifier
    if verifier is None:
        raise AuthenticationUnavailable
    return verifier.verify(credentials.credentials)


def document_transaction(request: Request):
    # The route closes the transaction before returning, including commit failures.
    return request.app.state.database.documents()


CurrentUser = Annotated[AuthenticatedUser, Depends(current_user)]
