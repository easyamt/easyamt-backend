# Document-grounded chat

Implemented locally on 2026-11-08: **456 tests passed, 5 live tests deselected, in 11.96 seconds**, with all **29 PostgreSQL cases** enabled. Domain/application coverage remains **100% of lines and branches**, with no new exclusions (726 statements, 206 branches). Ruff and the configured mypy check pass. No frontend, production SQL, deployment or paid live chat inference was performed.

## API and settings

`POST /v1/documents/{document_id}/chat` uses the existing Supabase Bearer JWT. Absent and foreign documents both return `404 not_found`; the document must be completed or the endpoint returns `409 document_not_ready`. The JWT alone supplies user identity. See the human-authored [request](../tests/fixtures/contract/chat-request.json) and [response](../tests/fixtures/contract/chat-response.json) examples and the OpenAPI examples.

Request fields are `message`, optional `history=[]`, required `output_language` (`es` or `en`) and optional `document_text=null`. Unknown fields and roles other than `user`/`assistant` are rejected. Whitespace-only questions/turns are invalid; surrounding whitespace is trimmed. Public requests exceeding the configured maximum history count return 422. The pure history helper retains the last N turns for internal trimming; the public endpoint does not silently accept a request outside its maximum.

Response fields are `scope`, `answer`, `citations`, `grounded`, `needs_clarification`, `suggested_followups`. Scopes are `document`, `general_duties`, `mixed`, `out_of_scope`. Out-of-scope output always discards the model's answer, citations, clarification flag and followups, replacing them with the exact supplied Spanish/English refusal. Provider safety blocks use that same normal HTTP 200 response.

Other stable RFC 9457 errors: `validation_error` 422, `quota_exceeded` 429, `llm_unavailable` 503, `llm_invalid_output` 502. Existing authentication/database errors are retained. Error responses do not echo questions, model output, SQL or JWTs.

All six new settings have defaults, bounds and comments in `.env.example`:

- `DAILY_CHAT_MESSAGES_PER_USER=50`, per `APP_TIMEZONE` calendar day.
- `CHAT_MAX_MESSAGE_CHARS=1000`.
- `CHAT_MAX_HISTORY_TURNS=10`, with zero disabling history.
- `CHAT_MAX_HISTORY_CHARS_PER_TURN=2000`.
- `CHAT_MAX_DOCUMENT_TEXT_CHARS=60000`.
- `CHAT_MAX_CONTEXT_CHARS=100000`, the additional configurable cap for the entire escaped context.

## Context and citations

The context builder serializes the owned summary, obligations (including conditions), deadline status/date/quote, tasks, warning codes/messages and verified evidence into the prescribed XML tags. Every inserted value is XML-escaped, including JSON. Data containing `</document_context><obligations>` cannot close or forge tags. Metadata reports the actual detected document language rather than hard-coding German.

The first SDK user turn contains this context, followed by history (assistant maps to model) and the new user question. The supplied system instruction is copied verbatim as `CHAT_SYSTEM_INSTRUCTION_V1`, substituting only `{output_language}`. No document text or history is interpolated into the system instruction. History and browser text remain untrusted data.

Browser text is memory-only. `[PAGE n]` labels become citation page numbers only within the document's stored page count. Unlabelled text can support page-null citations. The total cap includes XML escaping; optional document text and its sources are dropped first. Mandatory context still over cap produces 422 rather than truncating obligations, dates or closing tags.

Only stored evidence already marked `verified` enters `<verified_excerpts>`. Existing `page_only` and `unverified` evidence is not promoted to independent verification. Deadline quotes remain visible with their status and can support a page-null citation. Browser text can supply additional sources. Excluding weaker evidence from this specifically named block is a conservative deviation from sending all evidence there; scan-only documents may consequently have fewer citation sources.

Citation matching reuses the existing normalization and EvidenceValidator exact/fuzzy matcher, configured threshold, changed-number/negation safeguards and minimum 15 normalized characters. Supplied page numbers must agree with the source. A fuzzy match returns the original source spelling. Unicode and hyphenated line breaks preserve the original source slice. Internal synthetic geometry exists only to reuse the matcher; chat returns no PDF boxes and does not upgrade stored PDF verification.

Unsupported citations are discarded. No surviving citation yields `grounded=false`, including document/mixed answers. URLs absent from context are removed from answers/followups. Answers are capped at 3000 characters and followups at three strings of at most 120 characters; the Pydantic model-output schema enforces these limits too.

`grounded` indicates textual citation support, not semantic entailment of every sentence, authenticity of browser-provided text or legal correctness. Scope classification, resistance to malicious instructions, omission of personal details and legal disclaimers remain model responsibilities under the supplied instruction. Fake-provider scenarios exercise application behavior and context construction, not empirical model obedience. No real-model chat quality was evaluated here.

## Receipt dates

The supplied instruction forbids computing/changing deadline dates independently and directs the assistant to ask for the receipt date when status is `needs_anchor`. Chat does not derive arrival dates from the letter, upload time or conversation, and does not update anchors from a message. The client must submit an explicitly confirmed date through the existing authenticated `PATCH /v1/documents/{id}/anchors`; the deterministic engines recalculate without inference. Frontend prompting is outside this task.

## Quota, persistence and privacy

The use case validates input, reads the owned document, requires completion, increments the daily counter, loads analysis, builds context, calls Vertex and postprocesses. The counter transaction commits before inference. Provider failures do not undo it. Unauthorized, missing/foreign, unfinished and input-invalid requests consume no quota. Requests above the limit increment and return 429 without inference. A context-size failure after counter admission also consumes an increment.

`004_chat_usage.sql` follows the existing `003_verify_schema.sql`. It creates only `(user_id uuid, usage_date date, count integer)` with a composite primary key, nonnegative count check, auth.users FK with delete cascade, RLS and an owner-only SELECT policy matching baseline 002. No authenticated write policy is added. The trusted backend uses an atomic owner/day upsert; every query carries user_id even when the runtime role bypasses RLS. No startup DDL or migration-history rewrite is introduced.

No chat table, SDK conversation session, cache or message/document-text persistence is added. Text is hidden from dataclass/DTO reprs. Logs contain only model IDs, attempts, elapsed time and token counts. Counter commits and PostgreSQL concurrency are exercised with real SQL; tests use synthetic users/documents and never substitute the production DATABASE_URL.

## SDK and checks

Before writing calls, the installed `google-genai==3.0.0` code and [official SDK documentation](https://googleapis.github.io/python-genai/) were read. Verified locally: `Models.generate_content(*, model, contents, config)`, Content roles, JSON schema configuration, HttpOptions/HttpRetryOptions, `automatic_continuation=False` and the existing `vertexai=True` client setup. Current online examples may use a newer service alias; the implementation follows the installed package and preserves this repository's Vertex mode.

The adapter uses ADC, API v1, the configured project/EU location/model, per-request timeout and application-managed exponential backoff/jitter. SDK HTTP retries are disabled. A single schema repair and the shared transient retry budget do not reset each other. No API keys, key files, global fallback, sampling parameters, tools or SDK stateful chat API are used. Automatic continuation is disabled to prevent hidden continuation requests. The response schema inlines its citation definition and contains no recursive or unresolved refs.

A test exercises actual installed SDK serialization with AnonymousCredentials and captured transport: EU endpoint, role order, schema and absent sampling parameters are verified without a paid request. Real ADC authorization/model availability for this new chat call were not retested; previous PDF live results are separate historical evidence.

Ruff 0.14.0 and mypy 1.18.2 are new development-only dependencies in `requirements-dev.txt`; runtime dependencies are unchanged. Initial checking found 100 pre-existing Ruff findings (93 compact-line style findings, seven unused imports) and ten legacy typing findings. Ruff preserves the repository's compact-line style; seven unused test imports were removed. Mypy checks all ten new chat source files with typed definitions and untyped-body checking, following imported legacy modules silently. This does not claim full legacy-project type-check coverage.

Run `python -m ruff check app tests`, `python -m mypy`, then `python -m pytest -q`. To enable PostgreSQL and the unchanged coverage gate in Windows PowerShell 5.1:

```powershell
$ChatPython = '.\tmp\validation-venv\Scripts\python.exe'
$ChatDbName = 'easyamt-chat-pg'
$PreviousIntegrationUrl = $env:INTEGRATION_DATABASE_URL
$PreviousCoverageFile = $env:COVERAGE_FILE
$ChatStarted = $false
try {
    docker run --rm --detach --name $ChatDbName -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=easyamt-chat-only -e POSTGRES_DB=easyamt_chat_test -p '127.0.0.1::5432' postgres:17.11
    if ($LASTEXITCODE -ne 0) { throw 'Disposable PostgreSQL creation failed.' }
    $ChatStarted = $true
    $ChatReady = $false
    for ($Attempt = 0; $Attempt -lt 30; $Attempt++) {
        docker exec $ChatDbName pg_isready -U postgres -d easyamt_chat_test | Out-Null
        if ($LASTEXITCODE -eq 0) { $ChatReady = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $ChatReady) { throw 'Disposable PostgreSQL not ready.' }
    $ChatPort = (docker port $ChatDbName 5432).Trim()
    if ($LASTEXITCODE -ne 0 -or $ChatPort -notmatch '^127\.0\.0\.1:\d+$') { throw 'Unexpected test database port.' }
    $env:INTEGRATION_DATABASE_URL = 'postgresql+psycopg://postgres:easyamt-chat-only@' + $ChatPort + '/easyamt_chat_test'
    New-Item -ItemType Directory -Path tmp/chat-validation -Force | Out-Null
    $env:COVERAGE_FILE = Join-Path (Get-Location).Path 'tmp/chat-validation/.coverage'
    & $ChatPython -m coverage run -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
    & $ChatPython -m coverage report
    if ($LASTEXITCODE -ne 0) { throw 'Coverage failed.' }
} finally {
    if ($ChatStarted) { docker stop $ChatDbName | Out-Null }
    if ($null -eq $PreviousIntegrationUrl) { Remove-Item Env:INTEGRATION_DATABASE_URL -ErrorAction SilentlyContinue }
    else { $env:INTEGRATION_DATABASE_URL = $PreviousIntegrationUrl }
    if ($null -eq $PreviousCoverageFile) { Remove-Item Env:COVERAGE_FILE -ErrorAction SilentlyContinue }
    else { $env:COVERAGE_FILE = $PreviousCoverageFile }
}
```

The container password above is synthetic. Baselines 001–003 and migration 004 are applied/reapplied only to the disposable `_test` database. Production adoption remains a separately reviewed manual step. Local JUnit and coverage artifacts are in ignored `tmp/chat-validation/`.

Tests cover context injection/budgets, limits/history, citation guards/canonicalization, URLs/caps, refusals, all use-case branches, auth/ownership/errors, no content in captured logs or storage, plus [eight human-authored scenarios](../tests/fixtures/contract/chat-scenarios.json): document, general duties, off-topic, letter injection, legal advice, missing receipt date, personal data and forged assistant history. PostgreSQL checks the 51st message, 32 concurrent increments, user/day separation, RLS including denied owner writes, FK cascade, nonnegative counts and migration reapplication preserving data.

## File inventory and deviations

New production modules: `app/domain/chat/{__init__,entities,policy,context_builder,postprocess}.py`, `app/application/chat.py`, `app/api/chat.py`, `app/schemas/chat.py`, `app/infrastructure/llm/chat_provider.py`, `app/infrastructure/persistence/chat_usage.py`.

Extended production files: `app/domain/{ports,errors}.py`, `app/infrastructure/llm/{gemini_provider,prompts}.py`, `app/infrastructure/persistence/models.py`, `app/core/settings.py`, `app/api/problems.py`, `app/main.py`. The existing PDF interpretation method/pipeline and HTTP contracts were not changed.

Migration/config/docs: `migrations/004_chat_usage.sql`, `migrations/README.md`, `.env.example`, `pyproject.toml`, `requirements-dev.txt`, `README.md`, this guide and a testing-guide link. Tests/fixtures: `tests/unit/test_chat_{domain,application,provider}.py`, `tests/integration/test_chat_api.py`, `tests/integration/test_postgres_chat.py`, three `tests/fixtures/contract/chat-*.json` examples, and PostgreSQL migration/policy-count assertions. Seven unused imports were removed from existing tests solely for lint.

Deviations: collision-free migration number 004; additional total-context setting and fail-closed 422 for oversized mandatory context; actual detected language in metadata; verified-only stored excerpts; strict public history-count validation with a separate trimming helper; and a scoped mypy baseline because legacy code did not have a passing one. No new runtime dependency was needed. The feature remains local and requires migration/release before deployment; paid real-model chat, production IAM/SQL and frontend acceptance are unverified.
