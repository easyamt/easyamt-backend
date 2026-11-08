# EasyAmt Backend

Python and FastAPI backend with PostgreSQL connectivity through SQLAlchemy and psycopg. Configuration is loaded with pydantic-settings.

## Implemented

- FastAPI application and OpenAPI documentation.
- Environment-based configuration and CORS.
- PostgreSQL connection pool, connection/query timeouts and shutdown cleanup.
- Liveness and database readiness endpoints.
- Output-language identifiers: English (default), German and Spanish.
- Vertex AI configuration fields for project, location and ADC with an attached Cloud Run service account.
- Automated tests for startup, readiness and configuration.

## Project structure

```text
app/
  main.py             Application entry point
  api/                HTTP layer
  schemas/            Data schemas
  application/        Use cases and pipeline structure
    stages/           Pipeline stage modules
  domain/             Domain module structure
  infrastructure/
    auth/             Authentication adapter structure
    pdf/              PDF adapter structure
    llm/              LLM adapter structure
    persistence/      Database connection and persistence structure
  core/               Settings and shared utilities
tests/
  unit/               Configuration and database tests
  integration/        FastAPI endpoint tests
  fixtures/           Fixture directories
migrations/           SQL migration directory
docs/                 Architecture and setup documentation
```

## Installation

Use Python 3.11 or newer. Open PowerShell in the `easyamt-backend` directory containing `app/` and `requirements.txt`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

`requirements.txt` contains the pinned runtime and test dependencies. `.venv` holds the project's Python environment.

## Configuration

Edit `.env` with your local settings. `.env.example` documents the available variables; `.env` is excluded from Git.

The PostgreSQL connection uses the Supabase Session pooler:

```dotenv
DATABASE_URL=postgresql+psycopg://postgres.PROJECT_REF:URL_ENCODED_PASSWORD@POOLER_HOST:5432/postgres?sslmode=require
```

Replace the placeholders with your project connection details and percent-encode special characters in the database password.

The default frontend origin is `http://localhost:5173`. The default output language is `en`, followed by `de` and `es`.

## Run

From `easyamt-backend`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Keep the terminal open while using the backend. Press **Ctrl+C** to stop it. Run the same command to start it again.

Open [API documentation](http://127.0.0.1:8000/docs) to explore and execute the available endpoints.

## Endpoints

| Endpoint | Purpose | Successful response |
| --- | --- | --- |
| `GET /health` | Checks that the API is running | `200` with `{"status":"ok"}` |
| `GET /ready` | Checks PostgreSQL connectivity with `SELECT 1` | `200` with `{"status":"ready"}` |
| `GET /openapi.json` | Returns the API contract | `200` with the OpenAPI schema |
| `GET /docs` | Interactive documentation in development | Swagger UI |

`SELECT 1` checks database connectivity without reading or changing document data.
The existing `/healthz` and `/readyz` aliases remain available locally. Use `/health` and `/ready` on Cloud Run because its frontend reserves some paths ending in `z`.

With the server running, open a second PowerShell terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/ready
```

## Tests

From `easyamt-backend`:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m pip check
```

The tests cover application startup, readiness responses, database connection failures and Vertex configuration validation. Database behavior is isolated with test doubles.

## Documentation

The backend deployment target is Cloud Run in `europe-west3`; the frontend remains on Vercel. Attach `easyamt-backend@PROJECT_ID.iam.gserviceaccount.com` with `roles/aiplatform.user`. ADC uses that identity automatically; no Google JSON key, external federation or `GOOGLE_APPLICATION_CREDENTIALS` variable is required in production.

See [Cloud Run deployment](docs/cloud-run.md) and the [deployment template](deploy/cloud-run.yaml). The MVP background pipeline requires CPU always allocated and one minimum/maximum instance, with idle costs. Public ingress requires a separate decision; the PDF/LLM pipeline and JWT verification remain pending.

Automatic releases use [cloudbuild.yaml](cloudbuild.yaml): a push to `main` triggers Cloud Build, container tests, image publication and private Cloud Run deployment. The build account `easyamt-cloud-build` is separate from the runtime account `easyamt-backend`. See the deployment guide for the regional GitHub connection/trigger and required IAM permissions. Runtime secrets/model/CORS are configured separately and preserved across releases.

Cloud Run and Artifact Registry use `europe-west3`. Gemini 3.8 Flash inference uses `GOOGLE_CLOUD_LOCATION=eu` (the EU multi-region endpoint). Cloud Build configures these independently through `_REGION` and `_VERTEX_LOCATION`; it does not move the backend or fall back to global.

- [Architecture](docs/architecture.md)
- [SAD v1.3 LaTeX source](docs/sad/main.tex)
- [SAD v1.3 PDF](output/pdf/EasyAmt_SAD_v1.3_Cloud_Run.pdf)
- [Vertex AI configuration: ADC and service account](docs/vertex-ai.md)
- [Cloud Run deployment](docs/cloud-run.md)
- [Database review](docs/database-review.md)
- [Database catalog snapshot](docs/database-inspection.json)
