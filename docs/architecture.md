# Architecture blueprint
Source: SAD v1.3 Cloud Run amendment to the supplied SAD v1.2. The hosting and Google Cloud authentication amendment supersedes earlier deployment instructions.
Language amendment: English default, then German, then Spanish (en/de/es).

api -> application -> domain; infrastructure implements domain ports.
Only infrastructure imports PDF, Gemini, SQLAlchemy and JWT libraries.
Only domain/task_planner.py imports NetworkX. Settings are injected.
Every repository operation must be scoped by user_id.

The Python modules are reserved boundaries, not implemented business features.
Pipeline: inspect -> extract -> interpret -> validate -> plan -> persist.
PDF bytes remain in memory. Never log document content or credentials.

## Next implementation steps
1. Freeze Pydantic API/LLM schemas and contract fixtures.
2. Implement 001_init.sql and 002_rls.sql (five tables, owner policies).
3. Add synchronous SQLAlchemy/psycopg session-pooler adapters and JWT verification.
4. Implement document/task/account use cases and API routes.
5. Add PDF/Gemini adapters, evidence validation, deadlines and task planning.
6. Implement quotas, watchdog and transaction-safe persistence.
7. Add synthetic L1-L4 fixtures and enforce 100% domain/application branch coverage.
8. Configure Cloud Run in europe-west3, the attached easyamt-backend service account, Supabase and Vertex AI billing. No external keep-alive is required.

No migrations have been applied. Readiness now checks PostgreSQL with SELECT 1.

## Vertex AI amendment (ADR-017)
Gemini remains the model family; Vertex AI is the Google Cloud access service.
The LLMProvider boundary and domain/application design remain the same.
Developer API keys are removed from settings. Vertex mode is enforced.
Project, EU Vertex location and model are explicit configuration. Cloud Run hosts the backend in europe-west3; Gemini 3.8 Flash inference uses the EU multi-region location eu. These locations are separate: europe-west3 is not an available inference endpoint for this model. The SDK selects aiplatform.eu.rep.googleapis.com for eu; no global fallback is allowed. Model access and residency conditions must still be verified for the chosen project.
Authentication uses ADC: developer OAuth locally; the attached easyamt-backend service account and metadata service provide short-lived credentials on Cloud Run.
The runtime account has roles/aiplatform.user in the Vertex project. Its attachment and IAM permissions are deployment configuration, not application token-exchange code. Google service-account JSON keys and Workload Identity Federation are not part of this runtime architecture; GOOGLE_APPLICATION_CREDENTIALS must be absent on Cloud Run.
See [Vertex setup](vertex-ai.md). No live cloud connection or credit eligibility has been verified.
There is no Developer API or Google API-key fallback because the project explicitly requires Vertex AI.

## Deployment view

The React + TypeScript frontend is hosted on Vercel and calls FastAPI on Cloud Run over HTTPS with the user's Supabase bearer JWT. Supabase Auth and PostgreSQL remain unchanged. PyMuPDF, Pydantic and NetworkX remain inside the backend.

The backend calls Gemini through Vertex AI using ADC and its attached service account. Supabase authentication identifies the user; the Cloud Run service identity authorizes the backend's Google API calls. These are separate identities.

The MVP retains one uvicorn worker and one backend instance. Cloud Run must use instance-based billing / CPU always allocated, min instances 1 and max instances 1 so work can continue after the upload returns 202. These deployment constraints preserve ADR-006 and the in-memory concurrency cap; idle charges apply. Restarts and revision replacements can still interrupt jobs; the existing persisted status, watchdog and retry behavior remain required. A durable queue remains a future step.

The image listens on the platform-provided PORT. Database secrets are configured externally (Secret Manager in production); no PDF, OAuth credential or Google private key is baked into the image. Cloud Logging replaces the former host's log destination. The explicit Cloud Build pipeline builds/tests the container and releases it to Cloud Run on pushes to main, using the regional GitHub connection and a dedicated build account. See [Cloud Run deployment](cloud-run.md).
