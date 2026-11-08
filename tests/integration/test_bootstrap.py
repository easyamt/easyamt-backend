from fastapi.testclient import TestClient
from app.main import create_app
from app.core.settings import Settings

def test_health_and_readiness():
    client = TestClient(create_app(Settings(_env_file=None, database_url="")))
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/readyz").status_code == 503
    assert client.get("/ready").status_code == 503
    assert client.get("/openapi.json").status_code == 200

def test_production_hides_docs():
    client = TestClient(create_app(Settings(app_env="production", _env_file=None, database_url="")))
    assert client.get("/docs").status_code == 404


def test_ready_when_database_responds(monkeypatch):
    api = create_app(Settings(_env_file=None, database_url=""))
    monkeypatch.setattr(api.state.database, "is_ready", lambda: True)
    with TestClient(api) as client:
        assert client.get("/readyz").status_code == 200
        assert client.get("/readyz").json() == {"status": "ready"}
        assert client.get("/ready").status_code == 200
        assert client.get("/ready").json() == {"status": "ready"}
