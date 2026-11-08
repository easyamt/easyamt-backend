"""The manual smoke check must never incur cloud calls on import or bad config."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from google import genai


def load_smoke():
    spec = importlib.util.spec_from_file_location(
        "manual_vertex_smoke", Path(__file__).resolve().parents[2] / "test_vertex.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_import_does_not_create_a_google_client(monkeypatch):
    def unexpected_client(**kwargs):
        pytest.fail("Importing the smoke script must not create a Google client")

    monkeypatch.setattr(genai, "Client", unexpected_client)
    load_smoke()


def test_smoke_rejects_global_before_creating_client(monkeypatch):
    smoke = load_smoke()
    monkeypatch.setattr(smoke, "Settings", lambda: SimpleNamespace(
        google_cloud_project="test-project", google_cloud_location="global", gemini_model="test-model"
    ))
    monkeypatch.setattr(genai, "Client", lambda **kw: pytest.fail("No cloud call allowed"))
    with pytest.raises(SystemExit, match="EU Vertex location"):
        smoke.main()


@pytest.mark.parametrize("location", ["eu", "europe-west3"])
def test_smoke_uses_explicit_vertex_configuration_without_keys(monkeypatch, capsys, location):
    smoke = load_smoke()
    monkeypatch.setattr(smoke, "Settings", lambda: SimpleNamespace(
        google_cloud_project="test-project", google_cloud_location=location, gemini_model="test-model"
    ))
    calls = {}

    class FakeClient:
        def __init__(self, **kwargs):
            calls["client"] = kwargs
            self.models = self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def generate_content(self, **kwargs):
            calls["inference"] = kwargs
            return SimpleNamespace(text="synthetic OK")

    monkeypatch.setattr(genai, "Client", FakeClient)
    smoke.main()
    assert calls["client"] == {
        "vertexai": True, "project": "test-project", "location": location
    }
    assert calls["inference"]["model"] == "test-model"
    assert capsys.readouterr().out == "synthetic OK\n"
