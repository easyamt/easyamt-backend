import json
from time import time
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric import ec, rsa
import jwt
from jwt.exceptions import PyJWKClientConnectionError
import pytest

from app.core.settings import Settings
from app.domain.errors import AuthenticationUnavailable, Unauthorized
from app.infrastructure.auth.supabase import SupabaseTokenVerifier


def verifier(jwks, monkeypatch):
    result = SupabaseTokenVerifier("https://test-project.supabase.co", audience="authenticated", timeout=5, cache_seconds=300)
    monkeypatch.setattr(result.keys, "fetch_data", lambda: jwks)
    return result


@pytest.mark.parametrize("claim,value", [
    ("exp", int(time()) - 120), ("iss", "https://attacker.example/auth/v1"),
    ("aud", "service_role"), ("sub", "not-a-uuid"), ("sub", 42),
    ("nbf", int(time()) + 300), ("iat", int(time()) + 300),
    ("role", "anon"), ("role", "service_role"), ("role", None),
])
def test_rejects_invalid_claims(jwks, monkeypatch, token_factory, claim, value):
    with pytest.raises(Unauthorized):
        verifier(jwks, monkeypatch).verify(token_factory(**{claim: value}))


@pytest.mark.parametrize("claim", ["exp", "iss", "aud", "sub"])
def test_required_claims(jwks, monkeypatch, token_factory, claim):
    with pytest.raises(Unauthorized):
        verifier(jwks, monkeypatch).verify(token_factory(remove=(claim,)))


def test_valid_es256(jwks, monkeypatch, token_factory):
    user = uuid4()
    assert verifier(jwks, monkeypatch).verify(token_factory(user)).id == user


def test_wrong_signature(jwks, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    token = jwt.encode({"sub": str(uuid4()), "iss": "https://test-project.supabase.co/auth/v1", "aud": "authenticated", "exp": int(time()) + 300, "role": "authenticated"}, key, algorithm="ES256", headers={"kid": "test-key"})
    with pytest.raises(Unauthorized):
        verifier(jwks, monkeypatch).verify(token)


@pytest.mark.parametrize("token", ["", "malformed", "x" * 8193])
def test_malformed_or_oversized_token(jwks, monkeypatch, token):
    with pytest.raises(Unauthorized):
        verifier(jwks, monkeypatch).verify(token)


@pytest.mark.parametrize("algorithm,key", [("none", ""), ("HS256", "a" * 40)])
def test_no_unsigned_or_symmetric_fallback(jwks, monkeypatch, algorithm, key):
    token = jwt.encode({"sub": str(uuid4())}, key, algorithm=algorithm, headers={"kid": "test-key"})
    with pytest.raises(Unauthorized):
        verifier(jwks, monkeypatch).verify(token)


@pytest.mark.parametrize("kid", [None, "unknown", "x" * 129])
def test_invalid_or_unknown_kid(jwks, monkeypatch, token_factory, kid):
    with pytest.raises(Unauthorized):
        verifier(jwks, monkeypatch).verify(token_factory(headers={"kid": kid}))


def test_key_rotation_refetches_unknown_kid(jwks, monkeypatch, token_factory):
    v = verifier(jwks, monkeypatch)
    rotated = {"keys": [{**jwks["keys"][0], "kid": "rotated"}]}
    responses = iter([jwks, rotated])
    monkeypatch.setattr(v.keys, "fetch_data", lambda: next(responses))
    assert v.verify(token_factory(headers={"kid": "rotated"})).id


def test_jwks_network_error_is_unavailable(jwks, monkeypatch, token_factory):
    v = verifier(jwks, monkeypatch)
    def unavailable(*args, **kwargs):
        raise PyJWKClientConnectionError("private network details")
    monkeypatch.setattr(v.keys, "fetch_data", unavailable)
    with pytest.raises(AuthenticationUnavailable):
        v.verify(token_factory())


def test_rs256_and_algorithm_mismatch(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    user = uuid4()
    token = jwt.encode({"sub": str(user), "exp": int(time()) + 300, "aud": "authenticated", "iss": "https://test-project.supabase.co/auth/v1", "role": "authenticated"}, key, algorithm="RS256", headers={"kid": "rsa"})
    v = verifier({"keys": [{**public, "kid": "rsa", "alg": "RS256"}]}, monkeypatch)
    assert v.verify(token).id == user
    monkeypatch.setattr(v.keys, "get_signing_key", lambda kid: jwt.PyJWK({**public, "kid": "rsa", "alg": "RS512"}))
    with pytest.raises(Unauthorized):
        v.verify(token)


@pytest.mark.parametrize("url", ["http://project.supabase.co", "https://user:password@project.supabase.co", "https://project.supabase.co/wrong", "https://project.supabase.co?key=secret"])
def test_rejects_untrusted_project_url(url):
    with pytest.raises(ValueError):
        Settings(_env_file=None, supabase_url=url)


def test_local_supabase_only_outside_production():
    assert Settings(_env_file=None, supabase_url="http://127.0.0.1:54321").supabase_url
    with pytest.raises(ValueError):
        Settings(_env_file=None, app_env="production", supabase_url="http://127.0.0.1:54321")
