from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.core.settings import Settings

def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    api = FastAPI(title="EasyAmt API", version="0.1.0", docs_url=None if settings.app_env == "production" else "/docs", redoc_url=None)
    api.state.settings = settings
    api.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.cors_origins.split(",") if x.strip()], allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])
    @api.get("/healthz", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}
    @api.get("/readyz", tags=["health"])
    def ready() -> JSONResponse:
        return JSONResponse(status_code=503, content={"status": "not_ready", "reason": "Database adapter not implemented"})
    return api

app = create_app()
