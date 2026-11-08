import pytest
from pydantic import ValidationError
from app.core.settings import Settings

def test_vertex_configuration_loads_without_credentials(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "europe-west3")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    settings = Settings(_env_file=None)
    assert settings.google_cloud_project == "test-project"
    assert settings.google_cloud_location == "europe-west3"
    assert settings.google_genai_use_vertexai is True
    assert "gemini_api_key" not in Settings.model_fields
    assert "gcp_workload_identity_provider" not in Settings.model_fields
    assert settings.default_output_language == "en"

def test_developer_api_mode_is_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, google_genai_use_vertexai=False)
