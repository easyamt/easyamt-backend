# EasyAmt Backend

Python and FastAPI backend with PostgreSQL connectivity through SQLAlchemy and psycopg. Configuration is loaded with pydantic-settings.

## Implemented

- FastAPI application and OpenAPI documentation.
- Environment-based configuration and CORS.
- PostgreSQL connection pool, connection/query timeouts and shutdown cleanup.
- Liveness and database readiness endpoints.
- Output-language identifiers: English (default), German and Spanish.
- Vertex AI configuration fields for project, location and ADC with an attached Cloud Run service account.
- Supabase JWT verification through public JWKS: signature, issuer, audience, expiration and UUID user identity.
- Authenticated document-record creation, listing, retrieval and deletion with explicit ownership checks.
- Catalog-derived manual SQL baselines and read-only schema compatibility verification.
- Authentication, CRUD, isolation, migration and infrastructure tests; domain/application branch-coverage gate.
- Authenticated, memory-only PDF upload and background processing with bounded PyMuPDF extraction/rendering.
- A single fused Vertex Gemini OCR/interpretation request with structured Pydantic output, bounded retries and one repair allowance.
- Atomic persistence of candidate obligations/evidence, owner-scoped analysis/status, quotas and stale-job recovery.
- Stateless authenticated document chat, context-checked citations and an atomic daily counter.

Phases one through four are implemented in this checkout; releasing them still requires the normal reviewed deployment. The JSON metadata endpoint remains unchanged. Multipart upload performs interpretation, evidence matching, deadline resolution and deterministic task planning. Textual matching does not verify an obligation's meaning or legal accuracy. See [phase four](docs/phase-four-backend.md).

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

Use Python 3.13 to match the deployed container and CI. Open PowerShell in the `easyamt-backend` directory containing `app/` and `requirements.txt`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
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
| `POST /v1/documents` | Create a metadata record from JSON; Supabase bearer JWT required | `201` document and `Location` header |
| `GET /v1/documents` | List the current user's records, with `limit`/`offset` | `200` array |
| `GET /v1/documents/{document_id}` | Read an owned record | `200` document; absent/foreign IDs return `404` |
| `DELETE /v1/documents/{document_id}` | Delete an owned record and cascade existing children | `204` empty response |
| `POST /v1/documents/upload` | Multipart PDF, optional output language/receipt date; schedule candidate analysis | `202` queued metadata and status `Location` |
| `GET /v1/documents/{document_id}/status` | Owned upload state, safe failure code and stale-job recovery | `200` metadata/status |
| `GET /v1/documents/{document_id}/analysis` | Owned interpretation, obligations, evidence, deadlines and tasks | `200` analysis; `409` until completed |
| `POST /v1/documents/{document_id}/chat` | Questions about one completed owned document and German administrative duties | `200` reply; conversation never stored |

`SELECT 1` checks database connectivity without reading or changing document data.
The existing `/healthz` and `/readyz` aliases remain available locally. Use `/health` and `/ready` on Cloud Run because its frontend reserves some paths ending in `z`.

With the server running, open a second PowerShell terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/ready
```

## Testing / Pruebas

From the repository root, install `requirements.txt`, configure the ignored `.env`, then start the local API:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

In a second terminal, run the automated suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
if ($LASTEXITCODE -ne 0) { throw 'pytest failed.' }
```

The default suite uses synthetic signing keys, mocked JWKS/Vertex transport and isolated SQL adapters; it never calls paid Vertex inference or writes to Supabase. PostgreSQL tests require an explicit disposable `INTEGRATION_DATABASE_URL`; the guide supplies Docker setup, cleanup and the 100% domain/application coverage command. Billable tests have a separate `live` marker and explicit opt-in gate.

You can sign up/confirm/sign in through Supabase Auth's REST API from PowerShell, then use the resulting user JWT to test document CRUD, SQL persistence and two-user isolation without a frontend. Private Cloud Run testing uses an authenticated local proxy; no public access change is required.

Five verified fixtures live in [`tests/test_documents/`](tests/test_documents/): digital selectable text, scan-only OCR, a mixed digital/scanned annex, tables with dates/dependencies, and ambiguity/contradictions/prompt injection. Automated tests exercise extraction/rendering, upload, deterministic verification/date resolution and atomic persistence with mocked interpretations. The separately authorized [real Vertex follow-up](docs/TESTING.md#k6-authorized-vertex-follow-up-with-phase-three-validation) passed all five cases with the phase-three engines in 78.12 seconds. Two table-document quotes remained flagged unverified; a passing test does not imply every quote was accepted. Task/DAG planning belongs to phase four.

See **[the complete terminal testing guide](docs/TESTING.md)** for reproducible Windows PowerShell 5.1 commands, Linux/macOS notes, safe token handling, automated/container tests and bounded cleanup.

## Phase-two PDF processing

Keep the existing JWT/Supabase configuration. `POST /v1/documents/upload` accepts multipart `file`, optional `output_language` (`en/de/es`) and optional `receipt_date`. It validates the actual PDF, computes its hash, returns 202 and processes in a background task. Poll `/v1/documents/{id}/status`, then fetch `/v1/documents/{id}/analysis` when completed. **Completed means candidate interpretation persisted**, not evidence/legal verification.

Digital pages are extracted locally. Scanned/mixed pages are rendered and sent with page-labelled text in one structured Vertex call. Phase three matches citations against original digital words and computes dates; phase four sanitizes task dependencies, orders the checklist and propagates due dates with NetworkX. All results persist atomically to the existing five tables. No original PDF or full-page transcription is stored. Upload size, pages, native render/text budgets, concurrency, quotas and request deadlines are bounded.

See [implementation, decisions and known limitations](docs/phase-two-backend.md) and [PowerShell 5.1 multipart/live-test examples](docs/TESTING.md#j-phase-two-upload-and-candidate-analysis). ADC and the verified `eu`/`gemini-3.8-flash` configuration are unchanged; no new Google credentials or infrastructure are required.

El [registro completo de validación y correcciones del 2026-11-08](docs/phase-two-validation-2026-11-08.md) documenta los conflictos resueltos, el diagnóstico del error 400 de Vertex, los cambios de esquema y prompt, los resultados por ejecución, los comandos reproducibles y las verificaciones pendientes.

## Phase-three evidence and deadlines

`PATCH /v1/documents/{id}/anchors` accepts `receipt_date` and a missing `letter_date`, recalculates affected relative deadlines atomically and returns document detail without calling Gemini. JWT ownership is mandatory; absent/foreign IDs return 404, non-completed records 409, invalid bodies or overwriting an existing letter date 422. Explicit `receipt_date: null` clears that anchor.

Evidence states are `verified`, `page_only`, `unverified`; deadline states are `none`, `resolved`, `needs_anchor`, `unresolvable`. `GET /v1/documents/{id}/analysis` adds read-time `deadline.overdue` in `APP_TIMEZONE`. Digital matching uses `EVIDENCE_FUZZY_THRESHOLD=90` plus safeguards for changed numbers and negations; calendar months clamp to the last valid day. Business days and `other` anchors stay unsupported with warnings. The overall interpretation remains a candidate.

See [algorithms, API contract, persistence and validation report](docs/phase-three-backend.md) and [PowerShell 5.1 testing](docs/TESTING.md#k-phase-three-evidence-and-deadlines). The final local suite passed **286 tests with disposable PostgreSQL**, with **100% domain/application line and branch coverage**. The five live tests remain excluded from ordinary checks.

## Phase-four task planning and checklist

`GET /v1/documents/{id}` now includes obligations and ordered tasks for completed records; `/analysis` keeps its nested document shape and adds `tasks`. `PATCH /v1/tasks/{task_id}` accepts only `{"status":"todo"}` or `{"status":"done"}`. JWT ownership is mandatory. Blocking is computed from unfinished prerequisites; completing a blocked task or reopening a prerequisite with completed descendants returns 409. Repeating a state is idempotent.

`PATCH /v1/documents/{id}/anchors` recalculates obligation and task due dates in one transaction without inference, preserving IDs, edges, completion states and evidence. The planner uses prerequisite-to-dependent edges, deterministic cycle removal and lexicographical topological order by date, priority and original index. Unknown dates stay unknown unless a successor imposes a bound. Missing proposals fall back to one task per obligation. Task titles retain the linked obligation's action and conditions; unsupported standalone instructions are discarded with warnings.

See the [phase-four report](docs/phase-four-backend.md) and [PowerShell 5.1 test guide](docs/TESTING.md#l-phase-four-task-planning-and-checklist). The same multimodal model response includes task candidates; no separate planning call was added. Current prompt `phase4-v2` clarifies numeric relative deadlines and unquantified timing. The [live Vertex report](docs/phase-four-vertex-live.md) records four passes and one scanned-PDF failure with v1, its diagnosis, and a successful scan-only follow-up with v2; the remaining PDFs have not been rerun with v2.

## Document-grounded chat

`POST /v1/documents/{document_id}/chat` is documented in the [chat implementation and verification guide](docs/document-chat.md), with [request](tests/fixtures/contract/chat-request.json) and [response](tests/fixtures/contract/chat-response.json) fixtures. It accepts `message`, untrusted `history`, `output_language` (`es`/`en`) and optional browser `document_text`. It returns `scope`, `answer`, context-checked citations, `grounded`, `needs_clarification` and up to three followups. The existing Supabase JWT supplies ownership; the document must be completed.

Chat requires the reviewed manual `004_chat_usage.sql` migration after existing `001`–`003`. Only a user/day counter is stored, never conversation content. The 51st admitted request returns 429 by default. Provider failures consume quota. Missing/foreign documents return 404, unfinished documents 409, invalid inputs 422, unavailable inference 503 and invalid model output 502. Safety blocks and out-of-scope questions receive the fixed localized refusal with HTTP 200.

New commented settings in `.env.example`: `DAILY_CHAT_MESSAGES_PER_USER=50`, `CHAT_MAX_MESSAGE_CHARS=1000`, `CHAT_MAX_HISTORY_TURNS=10`, `CHAT_MAX_HISTORY_CHARS_PER_TURN=2000`, `CHAT_MAX_DOCUMENT_TEXT_CHARS=60000`, `CHAT_MAX_CONTEXT_CHARS=100000`. The counter uses `APP_TIMEZONE`. Oversized optional browser text is dropped from the total context first; oversized mandatory context returns 422 rather than silently truncating obligations. URLs outside context and unsupported citations are removed server-side. Context grounding does not prove browser-text authenticity, legal accuracy or semantic support for every sentence.

The new chat feature uses the configured model, EU Vertex location and ADC without sampling parameters, SDK conversations, automatic continuation or tools. No runtime dependencies were added. Development-only `requirements-dev.txt` supplies Ruff and mypy; run `python -m ruff check app tests` and `python -m mypy` after installation. Mypy covers the new chat modules because legacy code had no passing type-check baseline. Current validation: 456 tests passed with disposable PostgreSQL and 100% domain/application line and branch coverage. No live paid chat call or deployment was performed.

## Phase-one authentication and document records (historical contract)

The phase-one behavior below remains compatible; completed document GET responses additionally include phase-four obligations/tasks.

Configure `SUPABASE_URL` for the same project as the database and frontend. The existing project publishes ES256 keys. The verifier allows ES256/RS256, derives the issuer/JWKS URL from that trusted origin, caches the key set for 300 seconds and uses a five-second fetch timeout. Optional public settings are `SUPABASE_JWT_AUDIENCE=authenticated`, `SUPABASE_JWKS_TIMEOUT_SECONDS=5` and `SUPABASE_JWKS_CACHE_SECONDS=300`. No shared signing secret or backend service-role key is needed for user-token verification.

Obtain a user access token through the frontend's Supabase sign-in flow. The backend does not implement its own password/refresh-token endpoints. To exercise the local API without putting a token literal in shell history:

```powershell
$SecureAccessToken = Read-Host 'Supabase user access token' -AsSecureString
$AccessToken = [System.Net.NetworkCredential]::new('', $SecureAccessToken).Password
$DocumentHeaders = @{ Authorization = "Bearer $AccessToken" }
try {
    $CreatedDocument = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/v1/documents' -Headers $DocumentHeaders -ContentType 'application/json' -Body (@{
        file_sha256 = ('a' * 64)
        output_language = 'en'
        receipt_date = '2026-11-07'
    } | ConvertTo-Json)
    Invoke-RestMethod -Uri 'http://127.0.0.1:8000/v1/documents?limit=20&offset=0' -Headers $DocumentHeaders
    Invoke-RestMethod -Uri "http://127.0.0.1:8000/v1/documents/$($CreatedDocument.id)" -Headers $DocumentHeaders
    Invoke-RestMethod -Method Delete -Uri "http://127.0.0.1:8000/v1/documents/$($CreatedDocument.id)" -Headers $DocumentHeaders
} finally {
    $DocumentHeaders = $null
    $AccessToken = $null
    $SecureAccessToken = $null
}
```

Use a synthetic test user and synthetic metadata. The hash above is an example; phase one does not receive or verify PDF bytes. Only `file_sha256`, optional `output_language` and optional `receipt_date` are accepted. The verified token supplies ownership. Missing/invalid tokens produce 401; absent and foreign records both produce 404; invalid requests produce 422; unavailable authentication/database dependencies produce 503. Expected errors use RFC 9457 problem JSON without echoing tokens or submitted values.

Creation is JSON/201, not the SAD's future multipart/202 analysis submission. Records remain `queued` without a running pipeline. No PDF extraction, OCR, Gemini, evidence, date calculation or task-planning behavior is added. See [the complete phase-one contract and changed-file inventory](docs/phase-one-backend.md) and [migration adoption instructions](migrations/README.md). Existing Supabase tables are reused; do not run startup `create_all` or recreate production tables.

Cloud Run remains private. A private-service test needs Google invocation authorization **and** the Supabase user token: an authorized caller can send the Google identity token in `X-Serverless-Authorization` and the Supabase access token in `Authorization`. Browser/public invocation remains a separate release/access decision.

## Complete cloud deployment walkthrough

This walkthrough reproduces the infrastructure configured for EasyAmt on November 7, 2026. Commands use **Windows PowerShell**, run from the repository root. Follow the numbered sections in order for a new project. When maintaining the existing project, inspect the named resource first and reuse it; do not create duplicate connections, secrets, triggers or service accounts.

The release path is:

```text
GitHub: push to main
  -> regional Cloud Build trigger
  -> build container -> run isolated tests -> push image to Artifact Registry
  -> deploy image by digest to Cloud Run
  -> FastAPI uses Supabase PostgreSQL and runtime ADC for Vertex AI

Vercel hosts the React/TypeScript frontend.
Supabase Auth provides application user identities.
Cloud Run IAM independently controls who may invoke the backend service.
```

Deployment, database readiness and an earlier synthetic Gemini connectivity call have been verified. Source includes JWT/document CRUD, bounded PDF processing and phase-three deterministic evidence/deadline engines; these source changes still need the normal release process. Local real-model checks passed each synthetic PDF across the earlier correction runs. Task planning remains phase-four work. The deployed backend remains private; a browser application on Vercel cannot call it directly using only a Supabase JWT.

Use this sequence:

1. [Prepare tools and project variables](#1-prepare-tools-and-project-variables).
2. [Enable billing and APIs](#2-enable-billing-and-apis).
3. [Create identities and IAM grants](#3-create-identities-and-iam-grants).
4. [Configure Supabase and the local environment](#4-configure-supabase-and-the-local-environment).
5. [Create Secret Manager secrets](#5-create-secret-manager-secrets).
6. [Connect GitHub to Cloud Build](#6-connect-github-to-cloud-build).
7. [Create the automatic deployment trigger](#7-create-the-automatic-deployment-trigger).
8. [Configure the Cloud Run runtime](#8-configure-the-cloud-run-runtime).
9. [Verify HTTP and database connectivity](#9-verify-http-and-database-connectivity).
10. [Verify Vertex AI with runtime ADC](#10-verify-vertex-ai-with-runtime-adc).
11. [Configure the frontend and plan public access](#11-configure-the-frontend-and-plan-public-access).
12. [Operate releases, secrets and costs](#12-operate-releases-secrets-and-costs).
13. [Troubleshoot the errors encountered](#13-troubleshoot-the-errors-encountered).

### 1. Prepare tools and project variables

Install [Google Cloud CLI](https://docs.cloud.google.com/sdk/docs/install), Git and Python 3.13. Restart PowerShell after installation so the executables are on `PATH`. Docker Desktop is optional for local image checks; Cloud Build builds the production image remotely. A stopped local Docker daemon does not prevent the remote pipeline from running.

You need a Google account authorized to manage the target project, its billing, enabled APIs, service accounts and IAM policies. You also need access to the GitHub repository and permission to install/authorize Google Cloud Build's GitHub application. An organization administrator may need to approve that installation. These administrator capabilities belong to the person performing setup, not to FastAPI's runtime identity.

For a different installation, replace `$ProjectId` below with your own project ID. If that project does not exist yet, run the marked `projects create` command immediately after login, before selecting/describing the project. If the Git repository is private, complete Git Credential Manager's GitHub sign-in when cloning; Google CLI login does not authenticate Git.

For a fresh checkout:

```powershell
git clone https://github.com/easyamt/easyamt-backend.git
Set-Location easyamt-backend
git status
python --version
gcloud version
```

If the repository is already open, keep using its root directory. Verify that `Dockerfile`, `cloudbuild.yaml`, `requirements.txt`, `app/`, `tests/` and `test_vertex.py` exist. Keep any unrelated local changes when switching branches or preparing commits.

Set reusable variables in the same PowerShell session:

```powershell
$ErrorActionPreference = 'Stop'

# PowerShell 5.1 does not automatically throw on native command failures.
function Invoke-Gcloud {
    & gcloud @args
    if ($LASTEXITCODE -ne 0) {
        throw "gcloud failed with exit code $LASTEXITCODE. Fix the error before continuing."
    }
}

$ProjectId = 'gen-lang-client-0222987100'
$RunRegion = 'europe-west3'
$VertexLocation = 'eu'
$GeminiModel = 'gemini-3.8-flash'
$ServiceName = 'easyamt-backend'
$ArtifactRepo = 'easyamt-images'
$ConnectionName = 'easyamt-github'
$LinkedRepoId = 'easyamt-easyamt-backend'
$TriggerName = 'easyamt-deploy'
$GitHubOwner = 'easyamt'
$GitHubRepo = 'easyamt-backend'
$RuntimeSa = "easyamt-backend@$ProjectId.iam.gserviceaccount.com"
$BuildSa = "easyamt-cloud-build@$ProjectId.iam.gserviceaccount.com"

Invoke-Gcloud auth login
# New project only: choose your unique $ProjectId above and uncomment this line.
# Invoke-Gcloud projects create $ProjectId --name=EasyAmt
Invoke-Gcloud config set project $ProjectId
$ProjectNumber = (Invoke-Gcloud projects describe $ProjectId --format='value(projectNumber)').Trim()
$CloudBuildAgent = "service-$ProjectNumber@gcp-sa-cloudbuild.iam.gserviceaccount.com"
$OperatorEmail = (Invoke-Gcloud auth list --filter='status:ACTIVE' --format='value(account)').Trim()
$OperatorMember = "user:$OperatorEmail"
```

The reference project's number is `286055780157`; derive it rather than copying that number to another project. Commands below assume a human Google user is performing setup. An automated administrator would use its own appropriate IAM member type.

Cloud Run and Artifact Registry use **`europe-west3`**, which hosts FastAPI in Frankfurt. **`GOOGLE_CLOUD_LOCATION=eu` selects Vertex inference**, independently of hosting. `gemini-3.8-flash` was verified using the EU multi-region endpoint; attempting it through `europe-west3` returned a model-not-found error. The SDK routes `eu` to `https://aiplatform.eu.rep.googleapis.com`; no custom base URL is needed. Check the [model information](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-8-flash) and [supported locations](https://docs.cloud.google.com/gemini-enterprise-agent-platform/resources/locations) before changing either value. Do not introduce an automatic fallback to `global`.

### 2. Enable billing and APIs

The reference project already exists. For a new installation, create a project with a globally unique ID first, then select it and repeat the variable setup with that ID:

```powershell
# New project only; replace the example ID before running.
# gcloud projects create YOUR_UNIQUE_PROJECT_ID --name=EasyAmt
Invoke-Gcloud billing accounts list
```

In **Google Cloud Console -> Billing**, link the selected project to an active billing account. Alternatively, after obtaining its ID from the preceding list:

```powershell
# New/unlinked project only; replace the placeholder.
# gcloud billing projects link $ProjectId --billing-account=YOUR_BILLING_ACCOUNT_ID
Invoke-Gcloud billing projects describe $ProjectId
```

Confirm `billingEnabled: true`. Promotional credits do not remove the requirement for a usable billing account and do not guarantee every future charge is covered.

Enable the services used by this deployment:

```powershell
Invoke-Gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com aiplatform.googleapis.com iam.googleapis.com logging.googleapis.com cloudresourcemanager.googleapis.com --project=$ProjectId
Invoke-Gcloud services list --enabled --project=$ProjectId --format='value(config.name)'
```

The Vertex AI API is `aiplatform.googleapis.com`. Organization policies that prohibit service-account private keys can remain enabled. Cloud Run provides its own runtime identity through ADC; this setup does not create a Google JSON key, Workload Identity Federation pool, external OIDC provider or Google API key.

### 3. Create identities and IAM grants

There are three distinct machine identities:

- **Runtime account, `easyamt-backend`:** runs FastAPI, calls Vertex, and reads the two application secrets. Grant `roles/aiplatform.user` on the Vertex project and `roles/secretmanager.secretAccessor` on each application secret.
- **Build/deploy account, `easyamt-cloud-build`:** builds, publishes and deploys containers. Grant `roles/run.developer` and `roles/logging.logWriter` on the project, `roles/artifactregistry.writer` on the image repository, and `roles/iam.serviceAccountUser` on the runtime account.
- **Google-managed Cloud Build service agent, `service-PROJECT_NUMBER@gcp-sa-cloudbuild.iam.gserviceaccount.com`:** manages Cloud Build integration infrastructure. It retains its Google-managed `roles/cloudbuild.serviceAgent` role. During the CLI GitHub connection installation it temporarily needs Secret Manager Admin; afterward it needs access only to that connection's OAuth secret.

The build account does not need Vertex or Supabase secret access. The runtime account does not need Cloud Run administration, image publication or Secret Manager Admin. `roles/iam.serviceAccountUser` authorizes attaching an identity; it does not itself grant that identity's Vertex permissions.

Cloud Run also provisions its own Google-managed service agent, `service-PROJECT_NUMBER@serverless-robot-prod.iam.gserviceaccount.com`, with `roles/run.serviceAgent`. Preserve that managed grant; it supports platform operations such as pulling same-project images. This is distinct from the runtime account. The same-project setup does not require giving Artifact Registry Writer to FastAPI.

List existing accounts, then create only missing accounts:

```powershell
Invoke-Gcloud iam service-accounts list --project=$ProjectId --format='table(email,displayName)'

# Run each create command only if that account is absent.
Invoke-Gcloud iam service-accounts create easyamt-backend --display-name='EasyAmt Backend' --project=$ProjectId
Invoke-Gcloud iam service-accounts create easyamt-cloud-build --display-name='EasyAmt Cloud Build' --project=$ProjectId
```

Apply the project-scoped grants:

```powershell
Invoke-Gcloud projects add-iam-policy-binding $ProjectId --member="serviceAccount:$RuntimeSa" --role=roles/aiplatform.user
Invoke-Gcloud projects add-iam-policy-binding $ProjectId --member="serviceAccount:$BuildSa" --role=roles/run.developer
Invoke-Gcloud projects add-iam-policy-binding $ProjectId --member="serviceAccount:$BuildSa" --role=roles/logging.logWriter
```

Create the Docker image repository if it is absent:

```powershell
Invoke-Gcloud artifacts repositories list --location=$RunRegion --project=$ProjectId
# Create only if easyamt-images is absent in europe-west3.
Invoke-Gcloud artifacts repositories create $ArtifactRepo --repository-format=docker --location=$RunRegion --description='EasyAmt backend images' --project=$ProjectId
Invoke-Gcloud artifacts repositories add-iam-policy-binding $ArtifactRepo --location=$RunRegion --project=$ProjectId --member="serviceAccount:$BuildSa" --role=roles/artifactregistry.writer
```

Allow the build account to attach the runtime account. Allow the setup operator to attach the two accounts when creating jobs, runtime configuration and the trigger:

```powershell
Invoke-Gcloud iam service-accounts add-iam-policy-binding $RuntimeSa --project=$ProjectId --member="serviceAccount:$BuildSa" --role=roles/iam.serviceAccountUser
Invoke-Gcloud iam service-accounts add-iam-policy-binding $RuntimeSa --project=$ProjectId --member=$OperatorMember --role=roles/iam.serviceAccountUser
Invoke-Gcloud iam service-accounts add-iam-policy-binding $BuildSa --project=$ProjectId --member=$OperatorMember --role=roles/iam.serviceAccountUser
```

If the operator already has the required permissions through an administrator role, the last two explicit grants may be unnecessary. The operator also needs build/trigger management, Cloud Run deployment and IAM-policy editing capabilities for the setup commands. A project owner can perform the reference bootstrap; do not give Owner to either application service account.

For an existing installation, inspect grants without changing them:

```powershell
Invoke-Gcloud projects get-iam-policy $ProjectId --flatten='bindings[].members' --filter="bindings.members:serviceAccount:$RuntimeSa" --format='table(bindings.role,bindings.members)'
Invoke-Gcloud projects get-iam-policy $ProjectId --flatten='bindings[].members' --filter="bindings.members:serviceAccount:$BuildSa" --format='table(bindings.role,bindings.members)'
Invoke-Gcloud iam service-accounts get-iam-policy $RuntimeSa --project=$ProjectId
Invoke-Gcloud artifacts repositories get-iam-policy $ArtifactRepo --location=$RunRegion --project=$ProjectId
```

Cloud Build with a dedicated account and `CLOUD_LOGGING_ONLY` requires its log-writing grant. The trigger account must match the account declared in `cloudbuild.yaml`. See [user-specified build accounts](https://docs.cloud.google.com/build/docs/securing-builds/configure-user-specified-service-accounts) and [Cloud Run service identity](https://docs.cloud.google.com/run/docs/configuring/services/service-identity).

### 4. Configure Supabase and the local environment

In the Supabase dashboard, select the intended project:

1. Obtain its HTTPS project URL and publishable/anonymous key from the project's API settings. These are used by the frontend's Supabase client.
2. Obtain the backend secret/service-role key separately. This privileged credential belongs only in the backend environment/Secret Manager; never give it a `VITE_` prefix or include it in a browser bundle.
3. Open **Connect -> Session pooler** and copy the host, database, port and username for that project. The reference setup uses the session pooler on port `5432`, username `postgres.PROJECT_REF`, database `postgres`, and TLS.
4. Use the **database password**, not a Supabase API key, in the PostgreSQL URL. If the password is unknown, reset it in the database settings and update all affected consumers.

The pooler host is project-dependent; do not guess it from a region name. Session pooling also supports environments without direct IPv6 database connectivity. See [Supabase database connection methods](https://supabase.com/docs/guides/database/connecting-to-postgres).

Prepare the Python environment and private local file:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
git check-ignore .env
```

`git check-ignore` should print `.env`. Confirm that `.dockerignore` and `.gcloudignore` also exclude `.env`, local credentials and temporary files. The production image copies the application and dependencies; it does not include `.env` or the developer's ADC file.

Edit `.env` locally. This is the required shape; replace every uppercase placeholder with the actual value and do not commit the resulting file:

```dotenv
APP_ENV=development
LOG_LEVEL=INFO
PORT=8000
APP_TIMEZONE=Europe/Berlin
CORS_ORIGINS=http://localhost:5173
DEFAULT_OUTPUT_LANGUAGE=en
DATABASE_URL=postgresql+psycopg://postgres.PROJECT_REF:URL_ENCODED_PASSWORD@POOLER_HOST:5432/postgres?sslmode=require
SUPABASE_URL=https://PROJECT_REF.supabase.co
SUPABASE_SERVICE_ROLE_KEY=BACKEND_SUPABASE_SECRET_VALUE
SUPABASE_JWT_AUDIENCE=authenticated
SUPABASE_JWKS_TIMEOUT_SECONDS=5
SUPABASE_JWKS_CACHE_SECONDS=300
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=gen-lang-client-0222987100
GOOGLE_CLOUD_LOCATION=eu
GEMINI_MODEL=gemini-3.8-flash
GEMINI_TIMEOUT_SECONDS=90
GEMINI_MAX_RETRIES=1
MAX_UPLOAD_BYTES=5242880
MAX_PAGES=8
MIN_CHARS_PER_PAGE_DIGITAL=50
RENDER_DPI=150
EVIDENCE_FUZZY_THRESHOLD=90
DAILY_ANALYSES_PER_USER=5
DAILY_ANALYSES_GLOBAL=200
MAX_CONCURRENT_JOBS=2
PIPELINE_STALE_AFTER_SECONDS=180
```

`DATABASE_URL` uses SQLAlchemy's `postgresql+psycopg` driver prefix and `sslmode=require`. Percent-encode only the password component when it contains reserved characters such as `@`, `:`, `/`, `#` or `%`. Encoding the entire URL breaks its structure. To generate that setting without placing the password in shell history or printing it:

```powershell
$DatabaseEnvScript = @'
from getpass import getpass
from urllib.parse import quote
from dotenv import set_key

project_ref = input("Supabase project reference: ").strip()
pooler_host = input("Session pooler hostname (no scheme or port): ").strip()
password = getpass("Database password: ")
url = (
    f"postgresql+psycopg://postgres.{project_ref}:{quote(password, safe='')}"
    f"@{pooler_host}:5432/postgres?sslmode=require"
)
set_key('.env', 'DATABASE_URL', url)
print('DATABASE_URL saved in the ignored local .env file.')
'@
New-Item -ItemType Directory -Path tmp -Force | Out-Null
$DatabaseEnvScriptPath = Join-Path (Get-Location) 'tmp/setup-database-env.py'
[System.IO.File]::WriteAllText($DatabaseEnvScriptPath, $DatabaseEnvScript, (New-Object System.Text.UTF8Encoding($false)))
.\.venv\Scripts\python.exe $DatabaseEnvScriptPath
if ($LASTEXITCODE -ne 0) { throw 'Local database environment setup failed.' }
```

The script is saved before execution so Python can read interactive prompts from the terminal; piping a script into `python -` would consume its standard input. The temporary source file contains no password; only the ignored `.env` receives the resulting URL.

The remaining settings retain the architecture's existing defaults: 5 MiB/eight-page input, digital-text threshold of 50 characters per page, 150 DPI rendering, evidence matching threshold 90, daily limits of five per user/200 globally, two concurrent jobs and a 180-second stale-job threshold. They configure the implemented source pipeline; verify them on the actual deployed revision. `DEFAULT_OUTPUT_LANGUAGE` accepts `en`, `de` or `es`. `CORS_ORIGINS` is a comma-separated list of exact origins, including scheme and port, with no path or trailing slash.

For local Vertex development, Google CLI login and Application Default Credentials are separate:

```powershell
Invoke-Gcloud auth application-default login
Invoke-Gcloud auth application-default set-quota-project $ProjectId
```

This creates developer OAuth ADC outside the repository. The local Google user needs access to Vertex in the selected project, and permission to use it as the quota project. An administrator can grant `roles/aiplatform.user` and, if required, `roles/serviceusage.serviceUsageConsumer` to that **developer**, not to the build account. Do not set `GOOGLE_APPLICATION_CREDENTIALS` to `.env`; it is not a credential file. Cloud Run does not use this local login and does not need the ADC file uploaded.

For a developer who does not already have those permissions through an existing role, an authorized administrator can run:

```powershell
# Optional developer access; use the intended developer's email if different.
Invoke-Gcloud projects add-iam-policy-binding $ProjectId --member=$OperatorMember --role=roles/aiplatform.user
Invoke-Gcloud projects add-iam-policy-binding $ProjectId --member=$OperatorMember --role=roles/serviceusage.serviceUsageConsumer
```

Run local checks:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Use a second terminal to call `/health` and `/ready` as shown earlier. Stop uvicorn with Ctrl+C before continuing in that terminal. The default tests use synthetic JWT keys and isolated database adapters; the opt-in PostgreSQL suite is described above. They do not invoke a paid Gemini request. `test_vertex.py` is a separate, manual, billable local check; it is not proof of the production account's permissions.

### 5. Create Secret Manager secrets

Two application secrets are required:

- **`easyamt-database-url`**: the complete `DATABASE_URL` value, including driver prefix and `?sslmode=require`.
- **`easyamt-supabase-service-role-key`**: the backend Supabase secret/service-role key value.

Store only the value of each variable. Do not paste `DATABASE_URL=`, surrounding shell quotes, the secret's resource name or the entire `.env` file into its payload. A secret name and a secret payload are different things.

In the console, open **Security -> Secret Manager -> Create secret**:

1. Enter the secret name above.
2. Leave the optional secret type unset for these plain-text values.
3. Paste the corresponding value into **Secret value / Valor secreto**; a file upload is unnecessary.
4. Choose the replication policy deliberately. The CLI example below uses a user-managed replica in `europe-west3`.
5. Click **Create secret**. This also creates the first enabled version, normally version `1`.
6. Repeat for the second secret.

Alternatively, list existing secrets, then create only missing ones:

```powershell
Invoke-Gcloud secrets list --project=$ProjectId --format='table(name,replication)'
# These create empty global-resource secrets with an EU replica.
# Skip create for any secret that already exists.
Invoke-Gcloud secrets create easyamt-database-url --replication-policy=user-managed --locations=$RunRegion --project=$ProjectId
Invoke-Gcloud secrets create easyamt-supabase-service-role-key --replication-policy=user-managed --locations=$RunRegion --project=$ProjectId
```

The preceding resource names are `projects/PROJECT_ID/secrets/NAME`, despite their replica being in Europe. They are different from regional secrets whose names contain `/locations/REGION/`; that distinction matters for the GitHub OAuth secret later.

For newly created empty secrets, upload values from the ignored `.env` using stdin. The subprocess receives UTF-8 bytes, so PowerShell encoding, BOMs and literal quote characters are not added to the secret. This creates a **new version each time it runs**; do not rerun it just to inspect a secret.

```powershell
$env:EASYAMT_SETUP_PROJECT = $ProjectId
@'
import os
import subprocess
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

project = os.environ['EASYAMT_SETUP_PROJECT']
settings = dotenv_values('.env')
database_url = settings.get('DATABASE_URL', '')
backend_key = settings.get('SUPABASE_SERVICE_ROLE_KEY', '')
url = make_url(database_url)
if url.drivername != 'postgresql+psycopg' or url.query.get('sslmode') != 'require':
    raise SystemExit('Fix DATABASE_URL driver and TLS configuration before uploading.')
if not url.host or not url.username or not url.password or not backend_key:
    raise SystemExit('Complete the private .env values before uploading.')

for name, value in (
    ('easyamt-database-url', database_url),
    ('easyamt-supabase-service-role-key', backend_key),
):
    result = subprocess.run(
        ['gcloud.cmd', 'secrets', 'versions', 'add', name,
         f'--project={project}', '--data-file=-', '--quiet'],
        input=value.encode('utf-8'), capture_output=True,
    )
    if result.returncode:
        raise SystemExit(f'Upload failed for {name}; inspect IAM/API configuration in the console.')
    print(f'Created a new version of {name}; secret value was not printed.')
'@ | .\.venv\Scripts\python.exe -
if ($LASTEXITCODE -ne 0) { throw 'Secret upload failed.' }
Remove-Item Env:EASYAMT_SETUP_PROJECT

Invoke-Gcloud secrets versions list easyamt-database-url --project=$ProjectId
Invoke-Gcloud secrets versions list easyamt-supabase-service-role-key --project=$ProjectId
```

Record the actual enabled version numbers. This walkthrough pins numeric versions in Cloud Run for repeatable releases. The existing service was also tested with `latest`; when reproducing it, prefer a deliberate version number and update it explicitly after rotation.

Grant read access to the **runtime account** on each secret:

```powershell
Invoke-Gcloud secrets add-iam-policy-binding easyamt-database-url --project=$ProjectId --member="serviceAccount:$RuntimeSa" --role=roles/secretmanager.secretAccessor
Invoke-Gcloud secrets add-iam-policy-binding easyamt-supabase-service-role-key --project=$ProjectId --member="serviceAccount:$RuntimeSa" --role=roles/secretmanager.secretAccessor
Invoke-Gcloud secrets get-iam-policy easyamt-database-url --project=$ProjectId
Invoke-Gcloud secrets get-iam-policy easyamt-supabase-service-role-key --project=$ProjectId
```

In the Spanish console, the required role is **Secret Manager Secret Accessor / Accesor de secretos de Secret Manager** (`roles/secretmanager.secretAccessor`). **Administrador de Secret Manager** is broader than necessary. If it was granted during troubleshooting, first verify the Accessor binding, then remove the unnecessary Admin binding at the scope where it was granted. Creating a secret does not automatically let FastAPI read it.

### 6. Connect GitHub to Cloud Build

Use the **second-generation** Cloud Build repository connection in `europe-west3`. Inspect the existing state first:

```powershell
Invoke-Gcloud builds connections list --region=$RunRegion --project=$ProjectId
```

If `easyamt-github` is already `COMPLETE`, reuse it and proceed to repository linking. Do not start a new OAuth installation for every deployment.

For a new connection, the Google-managed Cloud Build service agent must exist. Enabling/using Cloud Build normally provisions it. Check **IAM -> Include Google-provided role grants** for `$CloudBuildAgent`. If it has not been provisioned, explicitly request its service identity:

```powershell
# Only if the service agent is not provisioned yet.
# Install the beta component interactively if prompted by your CLI installation.
gcloud beta services identity create --service=cloudbuild.googleapis.com --project=$ProjectId
if ($LASTEXITCODE -ne 0) { throw 'Provision the Cloud Build service agent before continuing.' }
```

A CLI installed through a package manager may require its corresponding beta package. On Windows, run component installation from a normal interactive terminal if the SDK reports that it cannot update its bundled Python non-interactively. This is a CLI installation issue, not a request to create a service-account key.

For CLI connection creation, grant the service agent temporary setup access, then create the connection:

```powershell
Invoke-Gcloud projects add-iam-policy-binding $ProjectId --member="serviceAccount:$CloudBuildAgent" --role=roles/secretmanager.admin
Invoke-Gcloud builds connections create github $ConnectionName --region=$RunRegion --project=$ProjectId
Invoke-Gcloud builds connections describe $ConnectionName --region=$RunRegion --project=$ProjectId
```

Open the authorization URI returned for **this connection**. Sign in to the appropriate Google/GitHub accounts, authorize Google Cloud Build and install/authorize its GitHub application for **only `easyamt/easyamt-backend`**. If GitHub requires organization approval, have an authorized organization administrator approve it.

If an old authorization link returns **404**, do not keep reusing it or construct an `AccountChooser` URL manually. Open [Cloud Build repositories](https://console.cloud.google.com/cloud-build/repositories), select the correct project, select **2nd gen** and `europe-west3`, open `easyamt-github` and continue the installation from its current authorization action. Return to PowerShell and inspect the connection again:

```powershell
Invoke-Gcloud builds connections describe $ConnectionName --region=$RunRegion --project=$ProjectId --format='yaml(name,installationState)'
```

Continue only when `installationState.stage` is **`COMPLETE`**. A connection in `PENDING_USER_OAUTH`, `PENDING_INSTALL_APP` or another pending state cannot yet fetch the repository.

#### Reduce the connection's temporary secret permissions

Cloud Build stores its GitHub authorization token in a separate OAuth secret. It is not a Supabase secret, a Google service-account JSON key or a value that belongs in `.env`. Inspect only its resource reference:

```powershell
$Connection = Invoke-Gcloud builds connections describe $ConnectionName --region=$RunRegion --project=$ProjectId --format=json | ConvertFrom-Json
$OAuthVersion = $Connection.githubConfig.authorizerCredential.oauthTokenSecretVersion
if (-not $OAuthVersion) { throw 'The completed connection did not report an OAuth secret version.' }
$OAuthSecretResource = $OAuthVersion -replace '/versions/[^/]+$', ''
$OAuthSecretId = ($OAuthSecretResource -split '/')[-1]
```

Grant Accessor on that one secret before removing the temporary project-wide Admin grant. The following handles both global and regional secret resource names. Regional secrets need the regional API endpoint as well as `--location`; using the global endpoint with a regional resource caused a resource-name error during setup.

```powershell
if ($OAuthSecretResource -match '/locations/([^/]+)/secrets/') {
    $OAuthRegion = $Matches[1]
    $PreviousSecretEndpoint = $env:CLOUDSDK_API_ENDPOINT_OVERRIDES_SECRETMANAGER
    try {
        $env:CLOUDSDK_API_ENDPOINT_OVERRIDES_SECRETMANAGER = "https://secretmanager.$OAuthRegion.rep.googleapis.com/"
        Invoke-Gcloud secrets add-iam-policy-binding $OAuthSecretId --location=$OAuthRegion --project=$ProjectId --member="serviceAccount:$CloudBuildAgent" --role=roles/secretmanager.secretAccessor
        Invoke-Gcloud secrets get-iam-policy $OAuthSecretId --location=$OAuthRegion --project=$ProjectId
    } finally {
        if ($null -eq $PreviousSecretEndpoint) {
            Remove-Item Env:CLOUDSDK_API_ENDPOINT_OVERRIDES_SECRETMANAGER -ErrorAction SilentlyContinue
        } else {
            $env:CLOUDSDK_API_ENDPOINT_OVERRIDES_SECRETMANAGER = $PreviousSecretEndpoint
        }
    }
} else {
    Invoke-Gcloud secrets add-iam-policy-binding $OAuthSecretId --project=$ProjectId --member="serviceAccount:$CloudBuildAgent" --role=roles/secretmanager.secretAccessor
    Invoke-Gcloud secrets get-iam-policy $OAuthSecretId --project=$ProjectId
}

# Remove only the temporary project-wide grant added for this installation.
Invoke-Gcloud projects remove-iam-policy-binding $ProjectId --member="serviceAccount:$CloudBuildAgent" --role=roles/secretmanager.admin
```

Retain the service agent's `roles/cloudbuild.serviceAgent` grant. Do not remove unrelated organization-managed bindings. See [GitHub connection setup](https://docs.cloud.google.com/build/docs/automating-builds/github/connect-repo-github) and [regional Secret Manager configuration](https://docs.cloud.google.com/secret-manager/regional-secrets/config-sm-rs).

#### Link the repository

```powershell
Invoke-Gcloud builds repositories list --connection=$ConnectionName --region=$RunRegion --project=$ProjectId
# Run create only when this GitHub repository is not already linked.
Invoke-Gcloud builds repositories create $LinkedRepoId --remote-uri="https://github.com/$GitHubOwner/$GitHubRepo.git" --connection=$ConnectionName --region=$RunRegion --project=$ProjectId
Invoke-Gcloud builds repositories list --connection=$ConnectionName --region=$RunRegion --project=$ProjectId --format='table(name,remoteUri)'
$RepositoryResource = "projects/$ProjectId/locations/$RunRegion/connections/$ConnectionName/repositories/$LinkedRepoId"
```

The existing linked resource is **`easyamt-easyamt-backend`**, even though the GitHub repository is `easyamt-backend`. If the console generated a different linked resource name for your installation, set `$LinkedRepoId` to that actual name and rebuild `$RepositoryResource`. The trigger needs the Cloud Build resource name, not the GitHub URL.

### 7. Create the automatic deployment trigger

Review [cloudbuild.yaml](cloudbuild.yaml) before enabling the trigger. It performs four ordered steps:

1. Build the existing Dockerfile and tag the image with `$COMMIT_SHA`.
2. Run `python -m pytest -q tests` inside that newly built image. The source tests and `test_vertex.py` are mounted read-only for test collection; production secrets and ADC files are not injected. These tests do not call Vertex.
3. Push the passing image to Artifact Registry.
4. Resolve its immutable digest and deploy that digest to Cloud Run using the runtime account.

The official builder images are pinned by digest. A failed build/test prevents publication and deployment. Cloud Build logs use Cloud Logging. `_REGION=europe-west3` controls hosting and image storage; `_VERTEX_LOCATION=eu` controls inference. The account IDs `easyamt-backend` and `easyamt-cloud-build` are referenced in the file: if you rename them, update those references as well as IAM and trigger configuration.

The Dockerfile uses Python 3.13.9, a non-root runtime user and a single uvicorn worker listening on `0.0.0.0:$PORT`. Production listens on the Cloud Run-provided port `8080`. Docker's `HEALTHCHECK` does not create Cloud Run health probes; the deploy step configures those explicitly.

Ensure the deployment files are present in **remote `main`** before running the trigger. Use the repository's usual reviewed merge process. If committing directly is appropriate for your repository, stage only the intended files, inspect the diff and push the commit to `main`; never stage `.env` or credential files. A local, unpushed `cloudbuild.yaml` cannot be used by a GitHub-triggered build.

List triggers to avoid a duplicate, then create the missing trigger:

```powershell
Invoke-Gcloud builds triggers list --region=$RunRegion --project=$ProjectId --format='table(name,id,filename,serviceAccount)'
# Create only if easyamt-deploy is absent.
Invoke-Gcloud builds triggers create github --name=$TriggerName --repository=$RepositoryResource --branch-pattern='^main$' --build-config=cloudbuild.yaml --region=$RunRegion --project=$ProjectId --service-account="projects/$ProjectId/serviceAccounts/$BuildSa"
Invoke-Gcloud builds triggers describe $TriggerName --region=$RunRegion --project=$ProjectId --format='yaml(name,filename,serviceAccount,repositoryEventConfig,approvalConfig)'
```

Expected configuration: the linked repository resource, push branch regex `^main$`, build file `cloudbuild.yaml`, dedicated build account, and no required manual approval. The reference trigger uses automatic execution; organizations can impose additional approval policies.

After trigger creation, a push to `main` starts the pipeline automatically. If `cloudbuild.yaml` was already pushed **before** the trigger existed, start the first build manually:

```powershell
# Starts a billable build/deployment. Do not also push just to start the same build.
Invoke-Gcloud builds triggers run $TriggerName --branch=main --region=$RunRegion --project=$ProjectId
Invoke-Gcloud builds list --region=$RunRegion --project=$ProjectId --limit=5 --format='table(id,status,createTime,substitutions.COMMIT_SHA)'
```

Copy the returned build ID to inspect that specific execution:

```powershell
$BuildId = Read-Host 'Build ID to inspect'
Invoke-Gcloud builds describe $BuildId --region=$RunRegion --project=$ProjectId --format='yaml(id,status,serviceAccount,results.images,logUrl)'
Invoke-Gcloud builds log $BuildId --region=$RunRegion --project=$ProjectId --stream
```

Wait for **`SUCCESS`**. The first deployment creates a private service with the basic application/Vertex environment. `/health` can succeed before Supabase settings exist; `/ready` is expected to fail until the next section is completed. Inspect Cloud Build logs if deployment never creates a ready revision.

### 8. Configure the Cloud Run runtime

Cloud Run environment configuration is attached to a service revision, not read from the developer's `.env`. Configure public settings and **secret references** separately. The attached service account is another service setting; putting its email in an environment variable does not attach it.

Set the intended Supabase URL, Vercel origin and **enabled numeric versions** from section 5:

```powershell
$SupabaseUrl = Read-Host 'Supabase project URL, such as https://PROJECT_REF.supabase.co'
$FrontendOrigin = Read-Host 'Exact production Vercel origin, such as https://YOUR_APP.vercel.app'
$DatabaseSecretVersion = Read-Host 'Enabled easyamt-database-url version number'
$SupabaseSecretVersion = Read-Host 'Enabled easyamt-supabase-service-role-key version number'
if ($DatabaseSecretVersion -notmatch '^\d+$' -or $SupabaseSecretVersion -notmatch '^\d+$') {
    throw 'Use the enabled numeric secret versions recorded in section 5.'
}
```

Generate a flags file to avoid PowerShell comma/quote parsing problems. It contains public configuration and secret references, **not secret values**, and is written under the ignored `tmp/` directory:

```powershell
New-Item -ItemType Directory -Path tmp -Force | Out-Null
$RuntimeFlags = @{
    '--project' = $ProjectId
    '--region' = $RunRegion
    '--service-account' = $RuntimeSa
    '--update-env-vars' = @{
        APP_ENV = 'production'
        LOG_LEVEL = 'INFO'
        APP_TIMEZONE = 'Europe/Berlin'
        CORS_ORIGINS = $FrontendOrigin
        DEFAULT_OUTPUT_LANGUAGE = 'en'
        SUPABASE_URL = $SupabaseUrl
        SUPABASE_JWT_AUDIENCE = 'authenticated'
        SUPABASE_JWKS_TIMEOUT_SECONDS = '5'
        SUPABASE_JWKS_CACHE_SECONDS = '300'
        GOOGLE_GENAI_USE_VERTEXAI = 'true'
        GOOGLE_CLOUD_PROJECT = $ProjectId
        GOOGLE_CLOUD_LOCATION = $VertexLocation
        GEMINI_MODEL = $GeminiModel
        GEMINI_TIMEOUT_SECONDS = '90'
        GEMINI_MAX_RETRIES = '1'
        MAX_UPLOAD_BYTES = '5242880'
        MAX_PAGES = '8'
        MIN_CHARS_PER_PAGE_DIGITAL = '50'
        RENDER_DPI = '150'
        EVIDENCE_FUZZY_THRESHOLD = '90'
        DAILY_ANALYSES_PER_USER = '5'
        DAILY_ANALYSES_GLOBAL = '200'
        MAX_CONCURRENT_JOBS = '2'
        PIPELINE_STALE_AFTER_SECONDS = '180'
    }
    '--update-secrets' = @{
        DATABASE_URL = "easyamt-database-url:$DatabaseSecretVersion"
        SUPABASE_SERVICE_ROLE_KEY = "easyamt-supabase-service-role-key:$SupabaseSecretVersion"
    }
}
$RuntimeFlagsPath = Join-Path (Get-Location) 'tmp/cloud-run-runtime-flags.json'
[System.IO.File]::WriteAllText($RuntimeFlagsPath, ($RuntimeFlags | ConvertTo-Json -Depth 8), (New-Object System.Text.UTF8Encoding($false)))
Invoke-Gcloud run services update $ServiceName --flags-file=$RuntimeFlagsPath
```

If `DATABASE_URL` or `SUPABASE_SERVICE_ROLE_KEY` was previously configured as a normal string variable, remove those two entries from the service's normal variables before adding secret references. The console permits doing both in one revision. For a private service, the CLI alternative is `gcloud run services update ... --remove-env-vars=DATABASE_URL,SUPABASE_SERVICE_ROLE_KEY` followed by the flags-file update; the intermediate revision can temporarily fail readiness. Do not run that removal against a correctly configured service.

#### Equivalent console steps

Open **Cloud Run -> easyamt-backend -> Edit & deploy new revision**:

1. In the container's **Variables & secrets** section, enter the public entries from `$RuntimeFlags['--update-env-vars']` as normal environment variables.
2. Use **Reference a secret** for `DATABASE_URL`; select `easyamt-database-url` and its enabled numeric version.
3. Reference `easyamt-supabase-service-role-key` as `SUPABASE_SERVICE_ROLE_KEY` with its enabled version.
4. In the security/service-account setting, select `easyamt-backend@PROJECT_ID.iam.gserviceaccount.com`.
5. Verify the container port and resource/scaling settings described below, then deploy the new revision and wait for it to become ready.

Do not put `easyamt-database-url` or `projects/.../secrets/...` in an ordinary `DATABASE_URL` value: FastAPI would receive that literal text rather than the connection string. The secret-reference control performs the retrieval.

Cloud Run injects `PORT`; do not add a conflicting manual `PORT` value. Production must not contain `GOOGLE_APPLICATION_CREDENTIALS`, `GOOGLE_API_KEY`, `GEMINI_API_KEY`, a Google JSON key or WIF provider/token settings. If old configuration contains one, remove that exact variable after inspecting it. ADC discovers the attached account and obtains short-lived metadata credentials automatically.

The pipeline applies one CPU, 1 GiB memory, HTTP concurrency eight, 300-second request timeout, one minimum/maximum instance and disabled CPU throttling. The startup and liveness probes call `/health`. These settings reserve CPU outside requests for the planned in-process background pipeline and incur idle costs. They do not guarantee that tasks survive a process restart or revision replacement. HTTP concurrency eight is separate from the planned application job limit of two; do not add workers, instances or split-revision traffic without revisiting coordination and quotas.

`cloudbuild.yaml` uses `--update-env-vars`, preserving the independently configured Supabase settings, secret references, model and CORS values on later releases. Its four managed entries (`APP_ENV`, Vertex switch, project and inference location) are reapplied by the pipeline. Change `_VERTEX_LOCATION` there as well if deliberately changing inference location.

See [Cloud Run environment variables](https://docs.cloud.google.com/run/docs/configuring/services/environment-variables) and [secret references](https://docs.cloud.google.com/run/docs/configuring/services/secrets).

### 9. Verify HTTP and database connectivity

Inspect selected configuration without dumping secret payloads:

```powershell
$Service = Invoke-Gcloud run services describe $ServiceName --region=$RunRegion --project=$ProjectId --format=json | ConvertFrom-Json
$ServiceUrl = $Service.status.url
$ReadyRevision = $Service.status.latestReadyRevisionName
$Service.status.conditions | Format-Table type,status,message
$Service.spec.template.spec.serviceAccountName
$Service.spec.template.spec.containers[0].image
$Service.spec.template.spec.containers[0].env | ForEach-Object {
    if ($_.valueFrom.secretKeyRef) {
        [PSCustomObject]@{ Name = $_.name; Source = 'Secret Manager'; Secret = $_.valueFrom.secretKeyRef.name; Version = $_.valueFrom.secretKeyRef.key }
    } else {
        [PSCustomObject]@{ Name = $_.name; Source = 'Environment'; Secret = ''; Version = '' }
    }
} | Format-Table
Invoke-Gcloud run services get-iam-policy $ServiceName --region=$RunRegion --project=$ProjectId
```

Expect a ready revision, the runtime account, a digest-pinned image and two secret references. The service should have no `allUsers`/`allAuthenticatedUsers` invoker binding, and its invoker IAM check must remain enabled. The pipeline preserves existing IAM: deploying a previously public service does not make it private automatically. Inspect **Cloud Run -> Security** if importing an existing service.

Grant the human tester invocation access on this service if they do not already have it:

```powershell
Invoke-Gcloud run services add-iam-policy-binding $ServiceName --region=$RunRegion --project=$ProjectId --member=$OperatorMember --role=roles/run.invoker
$IdentityToken = (Invoke-Gcloud auth print-identity-token).Trim()
try {
    Invoke-RestMethod -Uri "$ServiceUrl/health" -Headers @{ Authorization = "Bearer $IdentityToken" }
    Invoke-RestMethod -Uri "$ServiceUrl/ready" -Headers @{ Authorization = "Bearer $IdentityToken" }
} finally {
    $IdentityToken = $null
}
```

Expected responses: `/health` returns `200` with `{"status":"ok"}`; `/ready` returns `200` with `{"status":"ready"}` after a read-only `SELECT 1` against Supabase. Do not print or save the identity token. An unauthenticated request to the reference private service returns `403`, which is expected:

```powershell
try {
    $Response = Invoke-WebRequest -Uri "$ServiceUrl/health" -UseBasicParsing
    Write-Host "Unauthenticated status: $($Response.StatusCode)"
} catch {
    if ($_.Exception.Response) {
        Write-Host "Unauthenticated status: $([int]$_.Exception.Response.StatusCode)"
    } else { throw }
}
```

`/docs` is disabled in production, and `/` has no application route. A 404 at those paths does not establish a deployment failure. Use `/health` and `/ready`, not `/healthz` or `/readyz`: the Cloud Run frontend can intercept reserved paths ending in `z` before FastAPI sees them. See [reserved URL paths](https://docs.cloud.google.com/run/docs/known-issues#reserved-url-paths).

### 10. Verify Vertex AI with runtime ADC

A healthy HTTP service and working database do not prove Gemini access. Test with the **deployed image and runtime account**, rather than with the administrator's local credentials. This step creates a temporary Cloud Run Job, makes one small synthetic request, reads its logs and deletes the job. The request is billable and contains no PDF, account or personal data.

The setup operator needs Cloud Run job creation/execution/deletion and log-reading permissions, plus `iam.serviceAccounts.actAs` on the runtime account. The runtime account itself only needs the Vertex permission already granted. No extra secret grant is needed for this probe.

Refresh the production image and prepare a unique job name:

```powershell
$Service = Invoke-Gcloud run services describe $ServiceName --region=$RunRegion --project=$ProjectId --format=json | ConvertFrom-Json
$ProductionImage = $Service.spec.template.spec.containers[0].image
if ($ProductionImage -notmatch '@sha256:') { throw 'Use the deployed immutable image digest for the probe.' }
$JobName = 'easyamt-vertex-smoke-' + (Get-Date -Format 'yyyyMMddHHmmss')
New-Item -ItemType Directory -Path tmp/vertex-smoke -Force | Out-Null
```

Set the probe source as a PowerShell literal here-string:

```powershell
$Probe = @'
import json
import os
import time
import urllib.request
import google.auth
from google import genai
from google.genai import types
from pydantic import BaseModel

class SmokeResult(BaseModel):
    ok: bool

started = time.monotonic()
try:
    forbidden = ('GOOGLE_APPLICATION_CREDENTIALS', 'GOOGLE_API_KEY', 'GEMINI_API_KEY')
    if any(os.environ.get(name) for name in forbidden):
        raise RuntimeError('Probe must use native runtime ADC without key overrides.')
    request = urllib.request.Request(
        'http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/email',
        headers={'Metadata-Flavor': 'Google'},
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        identity = response.read().decode().strip()
    if identity != os.environ['EXPECTED_RUNTIME_ACCOUNT']:
        raise RuntimeError('Unexpected runtime identity.')
    credentials, adc_project = google.auth.default(
        scopes=['https://www.googleapis.com/auth/cloud-platform']
    )
    project = os.environ['GOOGLE_CLOUD_PROJECT']
    location = os.environ['GOOGLE_CLOUD_LOCATION']
    model = os.environ['GEMINI_MODEL']
    if location != 'eu':
        raise RuntimeError('This verified Gemini 3.8 probe expects the EU multi-region.')
    print(json.dumps({
        'event': 'VERTEX_SMOKE_START', 'identity': identity,
        'credential_type': type(credentials).__module__ + '.' + type(credentials).__name__,
        'project': project, 'adc_project': adc_project, 'location': location, 'model': model,
    }), flush=True)
    with genai.Client(
        vertexai=True, project=project, location=location, credentials=credentials,
        http_options=types.HttpOptions(
            api_version='v1', timeout=60000,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    ) as client:
        result = client.models.generate_content(
            model=model,
            contents='Synthetic connectivity test only. Set ok to true. No document or personal data is involved.',
            config=types.GenerateContentConfig(
                response_mime_type='application/json',
                response_schema=SmokeResult, max_output_tokens=256,
            ),
        )
    parsed = SmokeResult.model_validate_json(result.text)
    if parsed.ok is not True:
        raise RuntimeError('Unexpected structured response.')
    usage = result.usage_metadata
    print(json.dumps({
        'event': 'VERTEX_SMOKE_SUCCESS', 'result': parsed.model_dump(),
        'model_version': result.model_version,
        'elapsed_seconds': round(time.monotonic() - started, 2),
        'prompt_tokens': getattr(usage, 'prompt_token_count', None),
        'output_tokens': getattr(usage, 'candidates_token_count', None),
        'thinking_tokens': getattr(usage, 'thoughts_token_count', None),
        'total_tokens': getattr(usage, 'total_token_count', None),
    }), flush=True)
except Exception as exc:
    print(json.dumps({
        'event': 'VERTEX_SMOKE_ERROR', 'error_type': type(exc).__name__,
        'message': str(exc)[:1400],
        'elapsed_seconds': round(time.monotonic() - started, 2),
    }), flush=True)
    raise SystemExit(1)
'@
```

Build the job definition with only public Vertex settings. It does **not** copy Supabase secrets, the local `.env` or OAuth files:

```powershell
$Job = @{
    apiVersion = 'run.googleapis.com/v1'
    kind = 'Job'
    metadata = @{ name = $JobName }
    spec = @{
        template = @{
            spec = @{
                taskCount = 1
                parallelism = 1
                template = @{
                    spec = @{
                        serviceAccountName = $RuntimeSa
                        maxRetries = 0
                        timeoutSeconds = '120'
                        containers = @(@{
                            name = 'vertex-smoke'
                            image = $ProductionImage
                            command = @('python')
                            args = @('-c', $Probe)
                            resources = @{ limits = @{ cpu = '1'; memory = '512Mi' } }
                            env = @(
                                @{ name = 'GOOGLE_GENAI_USE_VERTEXAI'; value = 'true' }
                                @{ name = 'GOOGLE_CLOUD_PROJECT'; value = $ProjectId }
                                @{ name = 'GOOGLE_CLOUD_LOCATION'; value = $VertexLocation }
                                @{ name = 'GEMINI_MODEL'; value = $GeminiModel }
                                @{ name = 'EXPECTED_RUNTIME_ACCOUNT'; value = $RuntimeSa }
                            )
                        })
                    }
                }
            }
        }
    }
}
$JobPath = Join-Path (Get-Location) 'tmp/vertex-smoke/job.json'
[System.IO.File]::WriteAllText($JobPath, ($Job | ConvertTo-Json -Depth 20), (New-Object System.Text.UTF8Encoding($false)))
Invoke-Gcloud run jobs replace $JobPath --region=$RunRegion --project=$ProjectId
Invoke-Gcloud run jobs execute $JobName --region=$RunRegion --project=$ProjectId --wait
```

Read the structured logs. Delivery can take a short time; repeat the **log query**, not the execution, if entries have not arrived:

```powershell
$JobLogFilter = 'resource.type="cloud_run_job" AND resource.labels.job_name="' + $JobName + '"'
Invoke-Gcloud logging read $JobLogFilter --project=$ProjectId --freshness=1h --order=desc --limit=30 --format='json(timestamp,jsonPayload,textPayload)'
```

Expect `VERTEX_SMOKE_START` with the backend account and credential type `google.auth.compute_engine.credentials.Credentials`, followed by `VERTEX_SMOKE_SUCCESS` and `{"ok": true}`. JSON output is usually stored in `jsonPayload`; querying only `textPayload` can appear to show empty logs.

The verified reference request returned `{"ok":true}` in approximately 2.65 seconds, with 63 prompt, five output and 130 thinking tokens, 198 total. This is one connectivity observation, not a latency or price guarantee. It confirms metadata ADC, the runtime identity, Vertex permission, model/location compatibility and structured output. It does not validate the future PDF analysis workflow or its prompt quality.

After inspecting either success or failure, delete the temporary job:

```powershell
Invoke-Gcloud run jobs delete $JobName --region=$RunRegion --project=$ProjectId --quiet
```

If `execute` fails, the helper stops that block; run the log-query and delete blocks separately afterward. Do not leave diagnostic jobs scheduled or invoke them on every health check. The production image intentionally does not contain the root `test_vertex.py`; this probe uses `python -c` with that same image instead.

### 11. Configure the frontend and plan public access

In **Vercel -> frontend project -> Settings -> Environment Variables**, configure the frontend's existing variable names:

```dotenv
VITE_SUPABASE_URL=https://PROJECT_REF.supabase.co
VITE_SUPABASE_ANON_KEY=SUPABASE_PUBLISHABLE_OR_ANON_KEY
```

Select the applicable Production/Preview/Development scopes and redeploy the frontend after changing Vite variables; they are embedded at build time. Never put `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL` or Google credentials in Vercel's browser-exposed variables. In Supabase Auth, configure the frontend Site URL and the exact redirect URLs used by its login/callback flow for the chosen environments.

When wiring HTTP calls, configure the API base URL under the name actually read by the frontend code (for example `VITE_API_BASE_URL` **if implemented there**) and use `$ServiceUrl`. This backend repository cannot establish an unverified frontend variable contract. Set backend `CORS_ORIGINS` to the exact production origin; add explicitly approved preview/local origins if needed and redeploy a revision. Avoid a wildcard for credentialed requests.

The remaining access decision is separate from deployment:

1. Release and verify phase one's FastAPI JWT validation with real synthetic user sessions: signature/JWKS, issuer, audience, expiration and verified user identity.
2. Verify the implemented owner-scoped document CRUD after release. Apply the same ownership control to future job, evidence and task routes; knowing an object ID never grants access.
3. Verify the implemented upload quotas, concurrency and timeout controls after release before exposing paid AI endpoints; review abuse through the preserved metadata-only endpoint separately.
4. Test unauthorized, expired-token and cross-user requests, as well as successful authenticated requests.
5. Only after those controls exist, deliberately choose public Cloud Run HTTP invocation for the SPA or introduce an authenticated gateway/proxy design. Review and apply that IAM/access change separately.

The current service stays private. A Supabase JWT authenticates an application user; it is not a Google Cloud Run invoker identity token. CORS only controls browser cross-origin behavior and does not protect an API against direct requests. A successful Vercel deployment alone therefore does not complete browser-to-backend connectivity.

### 12. Operate releases, secrets and costs

#### Normal releases

After setup, merge/push the intended code to `main`. The trigger builds, tests, publishes and deploys automatically. Inspect the specific build's status, then repeat the authenticated `/health` and `/ready` checks. Verify the new revision's account, image digest, inference location and secret references. Paid inference is deliberately not part of normal unit tests, image builds or health probes.

Every matching push, including documentation-only commits, can start a build and deployment. Avoid combining a manual trigger run with a push intended to launch the same release. The pipeline deploys the repository root Dockerfile; do not point the trigger to an unrelated nested directory.

If Docker Desktop is available, an optional local image check is:

```powershell
docker build -t easyamt-backend:local .
if ($LASTEXITCODE -ne 0) { throw 'Local image build failed.' }
docker run --rm -p 8080:8080 --env APP_ENV=development easyamt-backend:local
```

That container can answer `/health`; it has no database or Google credentials by default. A local health response must not be mistaken for production readiness or Vertex access. Stop it with Ctrl+C. Cloud Build remains the reproducible remote build path when the local daemon is unavailable.

#### Secret rotation

Create a new enabled version in Secret Manager using the updated private value. Inspect the version metadata, update the corresponding numeric reference in `$RuntimeFlags`, write the flags file again, and apply it to Cloud Run. Verify `/ready` and the affected backend integration before disabling the old version. Keep the previous version enabled until rollback is no longer required. Do not read secret payloads into build logs or commit them as substitutions.

When using `latest`, an environment-variable secret is resolved when an instance starts; adding a version does not immediately replace the value in every running instance. Numeric references make the release's selected version explicit. A new secret value still needs an intentional rollout and validation.

#### Logs and rollback

Use Cloud Logging for the Cloud Run service and Cloud Build execution logs for release failures:

```powershell
$ServiceLogFilter = 'resource.type="cloud_run_revision" AND resource.labels.service_name="' + $ServiceName + '"'
Invoke-Gcloud logging read $ServiceLogFilter --project=$ProjectId --freshness=1h --order=desc --limit=50 --format='json(timestamp,severity,textPayload,jsonPayload)'
Invoke-Gcloud run revisions list --service=$ServiceName --region=$RunRegion --project=$ProjectId
```

Keep logs free of document text, prompts containing personal data, database passwords, API keys and authorization headers. Review errors locally before sharing logs.

For an incident, select a previously verified revision and direct all traffic to it:

```powershell
$PreviousRevision = Read-Host 'Previously verified Cloud Run revision name'
Invoke-Gcloud run services update-traffic $ServiceName --region=$RunRegion --project=$ProjectId --to-revisions="$PreviousRevision=100"
```

A revision includes its old environment, image and secret references. Check those before rollback: reverting to the original `europe-west3` inference setting would restore the Gemini 404. Avoid split traffic for the in-process job design. After a temporary pin to an old revision, deliberately restore traffic to the latest verified release with `gcloud run services update-traffic ... --to-latest`; inspect traffic after subsequent deployments rather than assuming the pin was removed.

#### Billing and retention

Create budget alerts in **Billing -> Budgets & alerts** for the project and review Cloud Run, Cloud Build, Artifact Registry, Secret Manager and Vertex usage. Alerts notify; they are not hard spending caps. Minimum instance one with CPU always allocated has idle charges. Build execution, image storage and synthetic inference can also be billed. Inspect billing reports/credit consumption separately; a successful model response does not prove that a particular credit program paid for it.

Keep image retention/cleanup policies compatible with the rollback window. A maximum instance count and application quotas reduce some usage paths but are not a complete billing limit. Durable background execution, multi-instance coordination and production user controls remain follow-up implementation work.

### 13. Troubleshoot the errors encountered

#### GitHub authorization link returns 404

The previously shared OAuth URL was not a reliable reusable entry point. Use the current connection's authorization action in Cloud Build Repositories, with the correct project, generation and region. Confirm `COMPLETE` before linking or triggering. Do not create another connection just because an old link expired or failed.

#### A secret exists but the revision cannot read it

Check the **attached runtime account**, not the build account or your human user. Give it `roles/secretmanager.secretAccessor` on each referenced secret, confirm the requested version is enabled, then deploy a new revision. Secret Manager Admin is unnecessary for runtime reads. Allow IAM propagation before a bounded retry; do not keep broadening permissions blindly.

#### Readiness fails although environment entries are present

Check whether `DATABASE_URL` is a real secret reference or an ordinary string containing a secret name. Then inspect the payload privately: SQLAlchemy prefix, actual project pooler host, username, encoded password, port `5432`, database and TLS query. `SUPABASE_URL` is the HTTPS API URL, not the PostgreSQL URL. `/health` can be 200 while `/ready` is 503 because liveness does not validate the database.

#### Gemini returns 404 for the publisher model

The first runtime synthetic test called `gemini-3.8-flash` at `europe-west3` because the pipeline reused the hosting region for inference. That endpoint did not offer the selected model. The error also mentioned project access, so the message alone did not prove an IAM failure. Keeping the same runtime identity and model but selecting `eu` produced a successful structured response. The fix separates `_REGION` from `_VERTEX_LOCATION` and uses `GOOGLE_CLOUD_LOCATION=eu`; adding keys, WIF or administrator roles would not solve that endpoint mismatch.

If this recurs for a different model, verify its exact ID, supported location, project access and enabled API before changing IAM. A 403 indicates a different diagnostic path: inspect the actual caller, Vertex role, billing/API state and any organization policy. A 429 requires quota/capacity and bounded-retry investigation rather than a location change to an unapproved geography.

#### `/healthz` returns a frontend 404

Cloud Run reserves some URL paths and can answer before the request reaches FastAPI. The deployment and probes now use `/health`; readiness uses `/ready`. The old aliases remain available locally. Test the supported path with a Google identity token before investigating application routing.

#### Cloud Build cannot deploy or publish

Inspect the trigger's service account and `cloudbuild.yaml` account: both must be `easyamt-cloud-build`. Check Artifact Registry Writer on the correct regional repository, Cloud Run Developer on the project, Logs Writer on the project, and Service Account User on `easyamt-backend`. Do not use the runtime account as the build account or rely on the Compute Engine default account's historical broad permissions.

#### Regional OAuth secret IAM command rejects the resource name

An OAuth secret with `/locations/europe-west3/` in its resource name uses the regional Secret Manager endpoint. Use both the endpoint override and `--location` as shown in section 6, then restore the previous process environment setting. This does not change the two global-resource application secrets with EU replication.

#### Frontend receives 403 even with a Supabase session

The reference Cloud Run service is private. A Supabase session token does not satisfy Google invoker IAM. Complete the user-authentication/access work in section 11 before deliberately exposing the service; changing CORS alone cannot resolve private-service IAM.

#### Final replication checklist

- Correct billed project; required APIs enabled.
- Separate runtime/build accounts with the scoped grants above; no Google service-account keys or WIF configuration.
- GitHub connection `COMPLETE`; intended repository linked; temporary service-agent Secret Manager Admin removed after scoped OAuth-secret access is verified.
- Regional trigger points at remote `main`, `cloudbuild.yaml` and the dedicated build account; a build finishes `SUCCESS`.
- Cloud Run is ready in `europe-west3`, uses the expected account and digest, preserves private invocation, and has explicit secret references with enabled versions.
- `GOOGLE_CLOUD_LOCATION=eu` and `GEMINI_MODEL=gemini-3.8-flash`; authenticated health/readiness return 200; unauthenticated invocation is rejected.
- One runtime-ADC synthetic request returns structured success; its temporary job is deleted.
- Vercel/Supabase public settings and redirect origins are configured for the actual frontend; phase-one JWT/document isolation is verified after release, and remaining quota/access work is tracked before public API exposure.
- Billing alerts, release inspection, secret rotation and rollback responsibilities are understood.

## Further documentation

The backend deployment target is Cloud Run in `europe-west3`; the frontend remains on Vercel. Attach `easyamt-backend@PROJECT_ID.iam.gserviceaccount.com` with `roles/aiplatform.user`. ADC uses that identity automatically; no Google JSON key, external federation or `GOOGLE_APPLICATION_CREDENTIALS` variable is required in production.

See [Cloud Run deployment](docs/cloud-run.md) and the [deployment template](deploy/cloud-run.yaml). The implemented in-process background pipeline requires CPU always allocated and one minimum/maximum instance, with idle costs. Public ingress requires a separate decision; JWT/document-record compatibility is described in [phase one](docs/phase-one-backend.md), and PDF candidate processing in [phase two](docs/phase-two-backend.md).

Automatic releases use [cloudbuild.yaml](cloudbuild.yaml): a push to `main` triggers Cloud Build, container tests, image publication and private Cloud Run deployment. The build account `easyamt-cloud-build` is separate from the runtime account `easyamt-backend`. See the deployment guide for the regional GitHub connection/trigger and required IAM permissions. Runtime secrets/model/CORS are configured separately and preserved across releases.

Cloud Run and Artifact Registry use `europe-west3`. Gemini 3.8 Flash inference uses `GOOGLE_CLOUD_LOCATION=eu` (the EU multi-region endpoint). Cloud Build configures these independently through `_REGION` and `_VERTEX_LOCATION`; it does not move the backend or fall back to global.

The backend deployment target is Cloud Run in `europe-west3`; the frontend remains on Vercel. Attach `easyamt-backend@PROJECT_ID.iam.gserviceaccount.com` with `roles/aiplatform.user`. ADC uses that identity automatically; no Google JSON key, external federation or `GOOGLE_APPLICATION_CREDENTIALS` variable is required in production.

See [Cloud Run deployment](docs/cloud-run.md) and the [deployment template](deploy/cloud-run.yaml). The source background pipeline requires CPU always allocated and one minimum/maximum instance, with idle costs. Public ingress requires a separate decision; verify the implemented JWT/PDF/evidence/deadline behavior on the released revision.

Automatic releases use [cloudbuild.yaml](cloudbuild.yaml): a push to `main` triggers Cloud Build, container tests, image publication and private Cloud Run deployment. The build account `easyamt-cloud-build` is separate from the runtime account `easyamt-backend`. See the deployment guide for the regional GitHub connection/trigger and required IAM permissions. Runtime secrets/model/CORS are configured separately and preserved across releases.

Cloud Run and Artifact Registry use `europe-west3`. Gemini 3.8 Flash inference uses `GOOGLE_CLOUD_LOCATION=eu` (the EU multi-region endpoint). Cloud Build configures these independently through `_REGION` and `_VERTEX_LOCATION`; it does not move the backend or fall back to global.

- [Architecture](docs/architecture.md)
- [SAD v1.3 LaTeX source](docs/sad/main.tex)
- [SAD v1.3 PDF](output/pdf/EasyAmt_SAD_v1.3_Cloud_Run.pdf)
- [Vertex AI configuration: ADC and service account](docs/vertex-ai.md)
- [Cloud Run deployment](docs/cloud-run.md)
- [Database review](docs/database-review.md)
- [Database catalog snapshot](docs/database-inspection.json)

### Analysis latency and diagnostics

The default request timeout is 90 seconds with one transient retry. The entire analysis job shares a 180-second budget (`PIPELINE_STALE_AFTER_SECONDS`), including PDF extraction, request attempts, backoff, the optional schema repair and subsequent stages. Each request timeout is capped by the remaining budget. SDK retries and automatic continuation are disabled; the maximum is three calls when a transient retry and schema repair are both needed. A late response is rejected with `analysis_timeout`. The deadline is cooperative; it cannot cancel remote processing or interrupt a blocking local operation.

Application logging uses `LOG_LEVEL=INFO` without enabling verbose SDK/HTTP logs. Each `vertex_attempt` event records a random operation ID shared by its attempts, model/location/prompt version, actual attempt number, repair flag, elapsed time, applied timeout, outcome, HTTP status when known, exception class and available token count. PDF text, model output, exception messages, provider bodies and tracebacks are excluded. These diagnostics distinguish provider errors from timeouts without changing public error codes. `GEMINI_TIMEOUT_SECONDS` and `GEMINI_MAX_RETRIES` also configure chat; the 180-second job budget applies to document analysis.
