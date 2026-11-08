"""Public registration precheck: intentionally reveals email membership, not credentials."""
from collections import deque
from threading import Lock
from time import monotonic

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

router = APIRouter(prefix="/v1/auth", tags=["registration"])


class RegistrationEmail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        value = value.strip()
        if value.count("@") != 1 or any(c.isspace() for c in value):
            raise ValueError("Invalid email")
        local, domain = value.split("@")
        if not local or not domain or "." not in domain:
            raise ValueError("Invalid email")
        return value


class RegistrationChecks:
    """Bounded, process-local limiter for the current single-instance deployment."""
    def __init__(self):
        self.attempts = deque(maxlen=60)
        self.lock = Lock()

    def allow(self, client: str) -> bool:
        now = monotonic()
        with self.lock:
            while self.attempts and self.attempts[0][0] <= now - 60:
                self.attempts.popleft()
            if len(self.attempts) >= 60 or sum(ip == client for _, ip in self.attempts) >= 10:
                return False
            self.attempts.append((now, client))
            return True


@router.post("/registration-check")
def registration_check(body: RegistrationEmail, request: Request, response: Response) -> dict[str, bool]:
    client = request.client.host if request.client else "unknown"
    if not request.app.state.registration_checks.allow(client):
        raise HTTPException(429, "Too many registration checks", headers={"Retry-After": "60", "Cache-Control": "no-store"})
    response.headers["Cache-Control"] = "no-store"
    return {"exists": request.app.state.database.email_exists(body.email)}
