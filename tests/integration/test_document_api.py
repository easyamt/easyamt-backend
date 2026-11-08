from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

def bearer(token):
    return {"Authorization": "Bearer " + token}


def create(client, token, **body):
    return client.post("/v1/documents", headers=bearer(token), json={"file_sha256": "a" * 64, **body})


def test_create_list_read_delete(api_client, token_factory, user_ids):
    token = token_factory(user_ids[0])
    response = create(api_client, token, output_language="de", receipt_date="2026-11-01")
    assert response.status_code == 201
    record = response.json()
    assert record["output_language"] == "de"
    assert record["receipt_date"] == "2026-11-01"
    assert record["status"] == "queued"
    assert record["stage"] is None and record["analyzed_at"] is None
    assert record["summary"] is None and record["warnings"] == []
    assert record["created_at"].endswith("Z")
    assert "user_id" not in record
    path = "/v1/documents/" + record["id"]
    assert response.headers["location"].endswith(path)
    assert api_client.get(path, headers=bearer(token)).json() == record
    assert api_client.get("/v1/documents", headers=bearer(token)).json() == [record]
    deleted = api_client.delete(path, headers=bearer(token))
    assert deleted.status_code == 204 and deleted.content == b""
    assert api_client.get(path, headers=bearer(token)).status_code == 404
    assert api_client.delete(path, headers=bearer(token)).status_code == 404
    assert api_client.get("/v1/documents", headers=bearer(token)).json() == []


def test_user_isolation_even_without_rls(api_client, token_factory, user_ids):
    alice, bob = map(token_factory, user_ids)
    alice_record = create(api_client, alice).json()
    bob_record = create(api_client, bob, file_sha256="b" * 64).json()
    path = "/v1/documents/" + alice_record["id"]
    for operation in (api_client.get, api_client.delete):
        denied = operation(path, headers=bearer(bob))
        absent = operation("/v1/documents/" + str(uuid4()), headers=bearer(bob))
        assert denied.status_code == absent.status_code == 404
        assert denied.json()["detail"] == absent.json()["detail"]
    assert api_client.get(path, headers=bearer(alice)).status_code == 200
    assert api_client.get("/v1/documents", headers=bearer(bob)).json() == [bob_record]


@pytest.mark.parametrize("field,value", [
    ("user_id", str(uuid4())), ("id", str(uuid4())), ("status", "completed"),
    ("summary", "injected result"), ("stage", "persisting"), ("file_name", "private.pdf"),
    ("page_count", 5), ("warnings", []),
])
def test_rejects_mass_assignment(api_client, token_factory, field, value):
    token = token_factory()
    response = create(api_client, token, **{field: value})
    assert response.status_code == 422
    assert api_client.get("/v1/documents", headers=bearer(token)).json() == []
    assert "input" not in response.json()
    assert response.json()["detail"] == "The request does not match the documented schema."


@pytest.mark.parametrize("body", [
    {}, {"file_sha256": "bad"}, {"file_sha256": "A" * 64},
    {"file_sha256": "a" * 65}, {"file_sha256": "g" * 64},
    {"file_sha256": "a" * 64, "output_language": "fr"},
    {"file_sha256": "a" * 64, "receipt_date": "bad-date"},
])
def test_invalid_body(api_client, token_factory, body):
    response = api_client.post("/v1/documents", headers=bearer(token_factory()), json=body)
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "validation_error"


def test_default_language_and_pagination(api_client, token_factory):
    api_client.app.state.settings.default_output_language = "de"
    token = token_factory()
    records = [create(api_client, token, file_sha256=f"{i:064x}").json() for i in range(4)]
    assert all(row["output_language"] == "de" for row in records)
    all_rows = api_client.get("/v1/documents", headers=bearer(token)).json()
    expected = sorted(records, key=lambda r: (r["created_at"], r["id"]), reverse=True)
    assert all_rows == expected
    page = api_client.get("/v1/documents?limit=2&offset=1", headers=bearer(token))
    assert page.json() == expected[1:3]
    assert api_client.get("/v1/documents?offset=100", headers=bearer(token)).json() == []


@pytest.mark.parametrize("path", [
    "/v1/documents?limit=0", "/v1/documents?limit=101", "/v1/documents?offset=-1",
    "/v1/documents/not-a-uuid",
])
def test_invalid_query_or_id(api_client, token_factory, path):
    assert api_client.get(path, headers=bearer(token_factory())).status_code == 422


@pytest.mark.parametrize("method,path", [
    ("post", "/v1/documents"), ("get", "/v1/documents"),
    ("get", "/v1/documents/" + str(uuid4())), ("delete", "/v1/documents/" + str(uuid4())),
])
@pytest.mark.parametrize("authorization", [None, "Basic anything", "Bearer bad-token"])
def test_every_document_route_requires_auth(api_client, method, path, authorization):
    response = getattr(api_client, method)(path, headers={"Authorization": authorization} if authorization else {})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["code"] == "unauthorized"
    assert response.headers["x-request-id"] == response.json()["request_id"]


def test_database_unavailable_is_safe(api_client, token_factory):
    api_client.app.state.database.sessions = None
    response = create(api_client, token_factory())
    assert response.status_code == 503
    assert response.json()["code"] == "database_unavailable"


def test_authentication_configuration_missing_is_closed(api_client, token_factory):
    api_client.app.state.token_verifier = None
    response = create(api_client, token_factory())
    assert response.status_code == 503
    assert response.json()["code"] == "authentication_unavailable"
    assert api_client.get('/health').status_code == 200


def test_expired_token_never_reaches_database(api_client, token_factory, monkeypatch, caplog):
    from time import time
    def unexpected_database_access():
        raise AssertionError('Unauthenticated request reached SQL')
    monkeypatch.setattr(api_client.app.state.database, 'documents', unexpected_database_access)
    token = token_factory(exp=int(time()) - 100)
    response = create(api_client, token)
    assert response.status_code == 401
    assert token not in response.text and token not in caplog.text


def test_jwks_outage_returns_safe_503(api_client, token_factory, monkeypatch):
    from jwt.exceptions import PyJWKClientConnectionError
    def unavailable():
        raise PyJWKClientConnectionError('private provider details')
    monkeypatch.setattr(api_client.app.state.token_verifier.keys, 'fetch_data', unavailable)
    response = create(api_client, token_factory())
    assert response.status_code == 503
    assert 'private' not in response.text
    assert response.headers['retry-after'] == '5'


def test_commit_failure_returns_error_and_rolls_back(api_client, token_factory, monkeypatch):
    # SessionTransaction invokes its own commit, so make the engine reject COMMIT.
    engine = api_client.app.state.database.engine
    from sqlalchemy import event
    def fail_commit(connection):
        raise OperationalError("private DSN", {}, Exception("private password"))
    event.listen(engine, "commit", fail_commit)
    token = token_factory()
    try:
        response = create(api_client, token)
        assert response.status_code == 503
        assert "private" not in response.text
    finally:
        event.remove(engine, "commit", fail_commit)
    assert api_client.get("/v1/documents", headers=bearer(token)).json() == []


def test_openapi_declares_security_and_phase_one_contract(api_client):
    schema = api_client.get("/openapi.json").json()
    for path, methods in schema["paths"].items():
        if path.startswith("/v1/documents"):
            for operation in methods.values():
                assert operation["security"] == [{"HTTPBearer": []}]
                assert "application/problem+json" in operation["responses"]["401"]["content"]
    create_operation = schema["paths"]["/v1/documents"]["post"]
    assert "201" in create_operation["responses"]
    assert set(create_operation["requestBody"]["content"]) == {"application/json"}
