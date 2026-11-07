# EasyAmt backend
FastAPI architecture scaffold. English is the default, followed by German and Spanish (en/de/es).

## First-time setup (PowerShell)
Run these commands from the easyamt-backend directory:
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```
There is one requirements.txt for runtime and test dependencies.
Optional configuration: copy `.env.example` to `.env` if `.env` does not already exist. Health checks work without credentials. Never commit real secrets.

## Start the server
```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Keep this terminal open. Visit http://127.0.0.1:8000/docs and try GET /healthz. Stop the server with Ctrl+C in its terminal.
Do not launch a second server on the same port. If port 8000 is unavailable, use `--port 8001` and visit http://127.0.0.1:8001/docs.

## Check from a second terminal
```powershell
Invoke-RestMethod http://127.0.0.1:8000/healthz
```
Expected: status ok.

## Tests
```powershell
.\.venv\Scripts\python -m pytest -v
```
Tests do not require a running server.

See [architecture](docs/architecture.md) for boundaries and backlog.
Business modules are placeholders; document processing, authentication and persistence are pending. /readyz returns 503 until database readiness is implemented.
Last applied migration: none.

## Vertex AI (SAD v1.1)
Gemini will be called through Vertex AI with ADC locally and Render WIF in production.
Use GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION, GOOGLE_GENAI_USE_VERTEXAI=true and GEMINI_MODEL; GEMINI_API_KEY is removed.
See [step-by-step setup](docs/vertex-ai.md). Cloud configuration and inference are pending; health checks do not call Google.
