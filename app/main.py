from contextlib import asynccontextmanager
from app.infrastructure.persistence.session import Database
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.core.settings import Settings
from app.core.logging import configure_logging
from app.api.documents import router as documents_router
from app.api.registration import router as registration_router, RegistrationChecks
from app.api.tasks import router as tasks_router
from app.api.chat import router as chat_router
from app.infrastructure.persistence.chat_usage import SqlChatUsageRepository
from app.api.problems import install_problem_handlers
from app.infrastructure.auth.supabase import SupabaseTokenVerifier
from app.application.pipeline import Pipeline
from app.domain.entities import ProcessingLimits
from app.infrastructure.pdf.pymupdf_reader import PyMuPdfReader
from app.infrastructure.pdf.upload import parse_upload
from app.infrastructure.llm.gemini_provider import GeminiProvider

def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)
    database = Database(settings.database_url)
    @asynccontextmanager
    async def lifespan(api: FastAPI):
        try:
            yield
        finally:
            database.close()
    api = FastAPI(lifespan=lifespan, title="EasyAmt API", version="0.1.0", docs_url=None if settings.app_env == "production" else "/docs", redoc_url=None)
    api.state.settings = settings
    api.state.database = database
    reader = PyMuPdfReader(
        max_pages=settings.max_pages, min_chars=settings.min_chars_per_page_digital, dpi=settings.render_dpi,
        image_threshold=settings.pdf_image_coverage_threshold, min_quality=settings.pdf_min_text_quality,
        max_pixels=settings.pdf_max_render_pixels, max_total_pixels=settings.pdf_max_total_render_pixels,
        max_text=settings.pdf_max_text_chars,
    )
    provider = GeminiProvider(project=settings.google_cloud_project, location=settings.google_cloud_location,
                              model=settings.gemini_model, timeout=settings.gemini_timeout_seconds,
                              retries=settings.gemini_max_retries, max_output_tokens=settings.gemini_max_output_tokens)
    api.state.pipeline = Pipeline(database, reader, provider, ProcessingLimits(
        max_bytes=settings.max_upload_bytes, stale_seconds=settings.pipeline_stale_after_seconds,
        concurrent_jobs=settings.max_concurrent_jobs, per_user_daily=settings.daily_analyses_per_user,
        global_daily=settings.daily_analyses_global,
    ), evidence_threshold=settings.evidence_fuzzy_threshold)
    api.state.parse_upload = parse_upload
    api.state.chat_provider = provider
    api.state.chat_usage_repository = lambda: SqlChatUsageRepository(api.state.database.sessions)
    api.state.token_verifier = SupabaseTokenVerifier(
        settings.supabase_url, audience=settings.supabase_jwt_audience,
        timeout=settings.supabase_jwks_timeout_seconds, cache_seconds=settings.supabase_jwks_cache_seconds,
    ) if settings.supabase_url else None
    install_problem_handlers(api)
    api.include_router(documents_router)
    api.state.registration_checks = RegistrationChecks()
    api.include_router(registration_router)
    api.include_router(tasks_router)
    api.include_router(chat_router)
    api.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.cors_origins.split(",") if x.strip()], allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"], expose_headers=["Location", "X-Request-ID"])
    # Cloud Run reserves some paths ending in z at its public frontend.
    @api.get("/health", tags=["health"])
    @api.get("/healthz", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}
    @api.get("/ready", tags=["health"])
    @api.get("/readyz", tags=["health"])
    def ready() -> JSONResponse:
        if database.is_ready():
            return JSONResponse(status_code=200, content={"status": "ready"})
        return JSONResponse(status_code=503, content={"status": "not_ready", "reason": "Database unavailable"})
    return api

app = create_app()
