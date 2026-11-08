"""Offline API fixtures: real signatures, real SQL, no Google/Supabase requests."""
import json
from time import time
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import pytest

from app.core.settings import Settings
from app.infrastructure.persistence.models import Base
from app.infrastructure.persistence.session import Database
from app.main import create_app

ISSUER = "https://test-project.supabase.co/auth/v1"


@pytest.fixture
def signing_key():
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def jwks(signing_key):
    key = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(signing_key.public_key()))
    return {"keys": [{**key, "kid": "test-key", "alg": "ES256", "use": "sig"}]}


@pytest.fixture
def token_factory(signing_key):
    def issue(user_id=None, *, headers=None, remove=(), **claims):
        payload = {
            "sub": str(user_id or uuid4()), "iss": ISSUER, "aud": "authenticated",
            "exp": int(time()) + 300, "iat": int(time()) - 1, "role": "authenticated",
            **claims,
        }
        for name in remove:
            payload.pop(name, None)
        token_headers = {"kid": "test-key", **(headers or {})}
        token_headers = {k: v for k, v in token_headers.items() if v is not None}
        return jwt.encode(payload, signing_key, algorithm="ES256", headers=token_headers)
    return issue


@pytest.fixture
def api_client(jwks, monkeypatch):
    api = create_app(Settings(
        _env_file=None, app_env="test", database_url="",
        supabase_url="https://test-project.supabase.co",
    ))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool).execution_options(schema_translate_map={"public": None})
    Base.metadata.create_all(engine)  # Test-only adapter. Production never creates tables.
    db = Database("")
    db.engine = engine
    db.sessions = sessionmaker(bind=engine, expire_on_commit=False)
    api.state.database = db
    # Mock public key transport, not JWT validation or the repository.
    monkeypatch.setattr(api.state.token_verifier.keys, "fetch_data", lambda: jwks)
    with TestClient(api) as client:
        yield client
    db.close()


@pytest.fixture
def user_ids():
    return uuid4(), uuid4()
