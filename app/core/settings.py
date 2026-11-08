from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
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
    gemini_timeout_seconds: int = Field(default=90, ge=1, le=120)
    gemini_max_retries: int = Field(default=1, ge=0, le=3)
    gemini_max_output_tokens: int = Field(default=16000, ge=256, le=32000)
    max_upload_bytes: int = Field(default=5242880, ge=1, le=5242880)
    max_pages: int = Field(default=8, ge=1, le=8)
    min_chars_per_page_digital: int = Field(default=50, ge=1)
    render_dpi: int = Field(default=150, ge=72, le=200)
    pdf_image_coverage_threshold: float = Field(default=0.2, gt=0, le=1)
    pdf_min_text_quality: float = Field(default=0.85, ge=0, le=1)
    pdf_max_render_pixels: int = Field(default=4000000, ge=10000, le=8000000)
    pdf_max_total_render_pixels: int = Field(default=24000000, ge=10000, le=32000000)
    pdf_max_text_chars: int = Field(default=120000, ge=1000, le=200000)
    evidence_fuzzy_threshold: int = Field(default=90, ge=0, le=100)
    daily_analyses_per_user: int = Field(default=5, ge=1)
    daily_analyses_global: int = Field(default=200, ge=1)
    max_concurrent_jobs: int = Field(default=2, ge=1, le=2)
    pipeline_stale_after_seconds: int = Field(default=180, ge=1, le=300)
    daily_chat_messages_per_user: int = Field(default=50, ge=1, le=10000)
    chat_max_message_chars: int = Field(default=1000, ge=1, le=10000)
    chat_max_history_turns: int = Field(default=10, ge=0, le=100)
    chat_max_history_chars_per_turn: int = Field(default=2000, ge=1, le=10000)
    chat_max_document_text_chars: int = Field(default=60000, ge=1, le=200000)
    chat_max_context_chars: int = Field(default=100000, ge=1024, le=500000)

    @field_validator('app_timezone')
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (KeyError, ValueError):
            raise ValueError('APP_TIMEZONE must be an IANA timezone') from None
        return value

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
