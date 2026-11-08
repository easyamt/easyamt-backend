# Architecture blueprint
Source: SAD v1.3 Cloud Run amendment to the supplied SAD v1.2. The hosting and Google Cloud authentication amendment supersedes earlier deployment instructions.
Language amendment: English default, then German, then Spanish (en/de/es).

api -> application -> domain; infrastructure implements domain ports.
Only infrastructure imports PDF, Gemini, SQLAlchemy and JWT libraries.
Only domain/task_planner.py imports NetworkX. Settings are injected.
Every repository operation must be scoped by user_id.

Phase one implements JWT verification and basic document records; phase two adds bounded PDF processing and fused multimodal interpretation. Phase three fills the existing normalization/evidence/date/validate modules and persists deterministic outcomes atomically. Only task planning remains deferred. See [phase one](phase-one-backend.md), [phase two](phase-two-backend.md) and [phase three](phase-three-backend.md).
Full SAD pipeline: inspect -> extract -> interpret -> validate -> plan -> persist. Current source executes deterministic validation against original digital words before the OCR merge, then persists results; the phase-four planning step is not executed.
PDF bytes remain in memory. Never log document content or credentials.

## Next implementation steps
1. Release/verify the additive /upload, /status and /analysis contracts; keep the phase-one JSON metadata contract compatible.
2. Adopt the catalog-derived SQL baseline using [migration instructions](../migrations/README.md). All five tables already exist; no production recreation is required.
3. Release the implemented synchronous document repository and JWKS JWT verification, then verify synthetic Supabase sessions against that revision.
4. Implement future task/account routes; document CRUD/upload/candidate analysis already exist.
5. Implement task planning and task-date propagation in the existing planner/stage modules (phase four); deterministic evidence and deadline engines are implemented.
6. Verify implemented upload admission, stale recovery and atomic persistence after release; review production abuse controls and durability.
7. Add synthetic L1-L4 fixtures and enforce 100% domain/application branch coverage.
8. Configure Cloud Run in europe-west3, the attached easyamt-backend service account, Supabase and Vertex AI billing. No external keep-alive is required.

The existing Supabase schema was inspected read-only. Baselines 001/002 are prepared, not newly applied to production; read-only 003 compatibility verification passed. The actual SELECT-only owner policies are preserved. Readiness checks PostgreSQL with SELECT 1, not full schema/auth compatibility.

Phase-one POST /v1/documents still accepts restricted JSON metadata and returns 201 without scheduling analysis. POST /v1/documents/upload accepts multipart and returns 202 with in-process work. All record operations derive ownership from the verified JWT and filter by owner because runtime SQL bypasses RLS; the global quota aggregate returns only a count. current_stage maps to API stage. Foreign IDs return 404. Phase-three evidence is labelled verified/page_only/unverified and deadlines none/resolved/needs_anchor/unresolvable. No tasks are created. Original PDF bytes/images/full page text remain in memory. No new migration is required for phase three.

PATCH /v1/documents/{id}/anchors locks the completed owned document, updates receipt or a missing letter date and recalculates affected relative deadlines in one transaction without inference or evidence changes. The API keeps metadata GET and nested analysis compatible; PATCH returns flat document detail. Overdue is computed at read time in APP_TIMEZONE. Match scores convert explicitly between the database's 0..1 and API's 0..100 scales. Evidence matching proves the presence of text, not the semantic/legal correctness of an obligation.

## Vertex AI amendment (ADR-017)
Gemini remains the model family; Vertex AI is the Google Cloud access service.
The LLMProvider boundary and domain/application design remain the same.
Developer API keys are removed from settings. Vertex mode is enforced.
Project, EU Vertex location and model are explicit configuration. Cloud Run hosts the backend in europe-west3; Gemini 3.8 Flash inference uses the EU multi-region location eu. These locations are separate: europe-west3 is not an available inference endpoint for this model. The SDK selects aiplatform.eu.rep.googleapis.com for eu; no global fallback is allowed. Model access and residency conditions must still be verified for the chosen project.
Authentication uses ADC: developer OAuth locally; the attached easyamt-backend service account and metadata service provide short-lived credentials on Cloud Run.
The runtime account has roles/aiplatform.user in the Vertex project. Its attachment and IAM permissions are deployment configuration, not application token-exchange code. Google service-account JSON keys and Workload Identity Federation are not part of this runtime architecture; GOOGLE_APPLICATION_CREDENTIALS must be absent on Cloud Run.
See [Vertex setup](vertex-ai.md). A runtime-ADC synthetic request has succeeded at eu; credit eligibility/consumption must be checked separately in billing reports.
There is no Developer API or Google API-key fallback because the project explicitly requires Vertex AI.

## Deployment view

The React + TypeScript frontend is hosted on Vercel; its intended API flow sends the user's Supabase bearer JWT to FastAPI on Cloud Run over HTTPS. The deployed service remains private until a separate access decision. Private testing requires Google invocation authorization in addition to the Supabase token. Supabase Auth and PostgreSQL remain unchanged. PyMuPDF, structured Gemini processing and deterministic evidence/date logic exist within the established boundaries; NetworkX task planning remains phase-four work.

The source backend calls Gemini through Vertex AI using ADC and its attached service account; the phase-two source has not been released by this implementation. Supabase authentication identifies the user; the Cloud Run service identity authorizes the backend's Google API calls. These are separate identities.

The MVP retains one uvicorn worker and one backend instance. Cloud Run must use instance-based billing / CPU always allocated, min instances 1 and max instances 1 so work can continue after the upload returns 202. These deployment constraints preserve ADR-006 and the in-memory concurrency cap; idle charges apply. Restarts and revision replacements can still interrupt jobs; the existing persisted status, watchdog and retry behavior remain required. A durable queue remains a future step.

The image listens on the platform-provided PORT. Database secrets are configured externally (Secret Manager in production); no PDF, OAuth credential or Google private key is baked into the image. Cloud Logging replaces the former host's log destination. The explicit Cloud Build pipeline builds/tests the container and releases it to Cloud Run on pushes to main, using the regional GitHub connection and a dedicated build account. See [Cloud Run deployment](cloud-run.md).
