from contextlib import asynccontextmanager
from app.infrastructure.persistence.session import Database
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.core.settings import Settings

def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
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
    api.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.cors_origins.split(",") if x.strip()], allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])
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
