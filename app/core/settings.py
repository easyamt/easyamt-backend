from typing import Literal
from urllib.parse import urlsplit
from pydantic import Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    port: int = 8000
    app_timezone: str = "Europe/Berlin"
    cors_origins: str = "http://localhost:5173"
    default_output_language: Literal["en", "de", "es"] = "en"
    database_url: str = ""
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_audience: str = Field(default="authenticated", min_length=1)
    supabase_jwks_timeout_seconds: int = Field(default=5, ge=1, le=30)
    supabase_jwks_cache_seconds: int = Field(default=300, ge=1, le=3600)
    google_genai_use_vertexai: bool = True
    google_cloud_project: str = ""
    google_cloud_location: str = ""
    gemini_model: str = ""
    gemini_timeout_seconds: int = 60
    gemini_max_retries: int = 2
    max_upload_bytes: int = 5242880
    max_pages: int = 8
    min_chars_per_page_digital: int = 50
    render_dpi: int = 150
    evidence_fuzzy_threshold: int = 90
    daily_analyses_per_user: int = 5
    daily_analyses_global: int = 200
    max_concurrent_jobs: int = 2
    pipeline_stale_after_seconds: int = 300

    @field_validator("supabase_url")
    @classmethod
    def validate_supabase_origin(cls, value: str, info: ValidationInfo) -> str:
        if not value:
            return value
        url = urlsplit(value)
        local = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1") and info.data.get("app_env") != "production"
        if (not url.hostname or (url.scheme != "https" and not local)
                or url.username or url.password or url.query or url.fragment or url.path not in ("", "/")):
            raise ValueError("SUPABASE_URL must be an HTTPS project origin (local HTTP is development-only)")
        return value.rstrip("/")

    @field_validator("google_genai_use_vertexai")
    @classmethod
    def require_vertex_mode(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Vertex AI mode is required by the architecture")
        return value
