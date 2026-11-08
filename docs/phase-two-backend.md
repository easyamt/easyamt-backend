# Phase two: PDF ingestion and candidate interpretation

This is the historical phase-two delivery record. [Phase three](phase-three-backend.md) now adds deterministic digital evidence matching, deadline resolution and anchor updates to new processing. The unverified/null-due-date statements below describe phase-two behavior and existing records that have not been reprocessed.

This implementation extends SAD v1.3 ADR-004/006/008/009/016/017 and preserves phase one's JSON metadata CRUD. It is source code in this checkout, not a production deployment. No frontend, Google IAM, organization policy, service account, cloud secret or production schema was changed.

## Compatibility and endpoints

Existing `POST /v1/documents` remains JSON metadata creation with **201** and no scheduled work. Existing list/get/delete responses remain compatible. New authenticated routes:

- **`POST /v1/documents/upload`**, multipart fields `file` (required PDF), `output_language` (optional `en/de/es`), `receipt_date` (optional ISO date). Returns **202** with the queued document metadata, server-computed SHA-256, and `Location` pointing at its status route. The owner is the verified JWT subject; extra fields such as `user_id` are rejected.
- **`GET /v1/documents/{document_id}/status`**, **200** metadata/status or **404**. It performs the bounded stale-state check and exposes safe error codes. A queued upload starts with `stage=inspecting`; a phase-one metadata-only record retains its original null stage and is not expired as a lost job.
- **`GET /v1/documents/{document_id}/analysis`**, **200** candidate interpretation, **409** when not completed, **404** for absent/foreign IDs. Its response contains `document`, `obligations` with candidate evidence/deadlines, and **`interpretation_verified=false`**.

All routes require the existing Supabase user bearer JWT. The new read/write operations include explicit owner predicates because the real SQL login bypasses RLS. No task, anchor-update or account-deletion endpoint was added. Keeping upload separate avoids replacing the existing phase-one POST contract with multipart.

Errors use the existing RFC 9457 response shape. Before registration, uploads can return `invalid_file` (400/415), `encrypted_pdf` (422), `too_many_pages` (422), `document_too_complex` (422), `file_too_large` (413), `validation_error` (422), `quota_exceeded` (429) or `service_busy` (503 with Retry-After). Invalid authentication returns 401 before parsing the multipart body.

## Implemented flow

1. Authenticate the user. Stream at most `MAX_UPLOAD_BYTES + 64 KiB` of multipart framing, then parse with a small in-memory multipart adapter. It accepts one file and the two documented scalar fields, ignores the original filename and never invokes disk-spooling `UploadFile` machinery.
2. Acquire one process-local job slot. Enforce PDF magic bytes, readable/unrepaired structure, encryption restrictions, nonzero/bounded pages, geometry and text complexity before creating a row. Compute SHA-256 from the actual bytes, not a client assertion.
3. In one database transaction, check UTC-day per-user/global counts and create the queued upload record with actual page information. PostgreSQL uses a transaction-level advisory lock around count+insert to avoid concurrent quota overrun. Counts conservatively include all documents created that day, including phase-one metadata records. This preserves the existing metadata endpoint's behavior but means those records can consume upload capacity; this is not a separate billing ledger.
4. Return 202 and run the synchronous pipeline as a FastAPI background task. Each stage uses a new short SQL transaction; no connection is held during the model call. Claiming a queued upload is conditional, so a second claim cannot start another model call for that same job.
5. Extract page-labelled digital text, ordered text blocks/words and normalized, rotation-aware coordinates with PyMuPDF. Render only pages that need visual recognition into bounded RGB PNGs.
6. Make **one structured multimodal Gemini request** for OCR and interpretation jointly. Digital pages contribute text; scanned/mixed pages contribute their numbered image and available digital text. No independent OCR request is made.
7. Parse/validate the model JSON with Pydantic, including obligation limits, positive relative quantities, date shapes, unique local IDs, exact visual-transcription page set and evidence page bounds. This is structural validation, not proof that a quote or obligation is true.
8. Build a page-preserving unified representation: visual transcription replaces incomplete digital text instead of concatenating duplicate content. Original digital boxes remain available as digital-source information; they are not asserted to locate OCR words. Rendered PNG references are dropped once no longer needed.
9. Persist document fields, obligations and candidate evidence in **one transaction**. Mark completed only in that transaction. On failure, roll it back and write a safe failed status separately. No partial obligation/evidence result is exposed as completed.

Stages use the real database's vocabulary: queued/`inspecting`, then processing with `extracting`, `interpreting`, `validating`, `persisting`, then completed with null stage. No `ocr`, `pdf_validation` or other incompatible stage value is inserted. `validating` here means structural validation; there is deliberately no evidence engine, relative-date resolver or `planning` step yet.

## OCR detection and intermediate page data

The reader considers non-whitespace digital character count, printable/replacement-character quality and visible raster-image coverage. A page needs visual recognition if it has too little text, poor text quality or significant raster content. Sources are `digital`, `ocr` and `mixed`; order, page number, dimensions, blocks, words and extraction warning codes remain available in memory.

Defaults:

```dotenv
MAX_UPLOAD_BYTES=5242880
MAX_PAGES=8
MIN_CHARS_PER_PAGE_DIGITAL=50
RENDER_DPI=150
PDF_IMAGE_COVERAGE_THRESHOLD=0.2
PDF_MIN_TEXT_QUALITY=0.85
PDF_MAX_RENDER_PIXELS=4000000
PDF_MAX_TOTAL_RENDER_PIXELS=24000000
PDF_MAX_TEXT_CHARS=120000
GEMINI_MAX_OUTPUT_TOKENS=16000
```

Each PNG is capped at a safe scale; total PNG bytes also have a 16 MiB adapter cap. Pixel/text caps reject pathological inputs rather than sending unbounded content. Native PyMuPDF calls are serialized with a lock because the library is not generally safe for simultaneous threaded access. Documents close in `finally`; original PDFs, full page text, OCR transcriptions and images are never stored in PostgreSQL or application logs. Only results, candidate quotes and compact provenance/uncertainty metadata persist.

Limitations: image coverage sums can overestimate overlapping images and flag a large decorative logo; small embedded scans below the threshold can be missed. Vector-only table layout is represented by ordered text/blocks, not a complete table-reconstruction engine. Pixel/text limits are application safeguards, not a hard sandbox around every native parser allocation. A native parser crash or OS memory kill still requires process/revision recovery. No embedded scripts or external URLs are executed/fetched by this pipeline.

## Gemini and structural output

The pinned `google-genai==3.0.0` adapter uses `vertexai=True`, explicit project/location/model, v1 JSON schema output and ADC. It creates/closes a client only when a worker needs inference. Health/startup do not obtain Google credentials or make model calls. Project/model must be configured and location must be `eu` or an explicit EU region; the verified deployment continues to use **`eu`** for `gemini-3.8-flash`, separate from Cloud Run **`europe-west3`**. No API key, private JSON key, WIF, AI Studio fallback or sampling overrides are introduced.

The versioned system instruction treats every PDF string, image and quoted AI instruction as untrusted document data. It requests source-language evidence quotes, output-language explanations, faithful visual transcription and explicit illegibility/uncertainty. It distinguishes corrections, cancelled payments, optional advice, internal dates and conditional duties. It has no tools or URL access. Prompt rules and typed output reduce some failure paths; **without phase-three verification or live model evaluation they do not prove semantic accuracy or injection resistance**.

`InterpretationOutput` contains document type, detected language, optional sender/reference/letter date, summary, up to 20 obligation candidates, uncertainties and visual-page transcriptions. Obligations carry action/description, required documents, conditions, payment text, consequence, literal deadline mentions, original quotes/page numbers and an optional ordinal confidence label. Missing values are null; dates are structurally parsed, never arithmetically resolved. Tasks/priorities/dependencies and model-supplied verification flags are forbidden.

The Vertex generation schema is a structural projection of that model: object fields, required fields, enums, nullability, references and rejection of extra properties are retained. Length, range, array-count, pattern and date-format constraints are enforced by the unchanged Pydantic validator after generation. Sending the full validation schema caused real PDF requests to fail with `400 INVALID_ARGUMENT`; projecting those constraints out of the wire schema made the same request succeed. This follows Google's [guidance on schema complexity](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/multimodal/control-generated-output#considerations). Token, timeout, retry and one-repair limits still apply.

The ordinary success path is one request. Explicit transient errors (429/selected 5xx or transport/timeouts) can retry at most `GEMINI_MAX_RETRIES` times with bounded exponential backoff/jitter. SDK internal retries are disabled to prevent multiplied retries. One structural repair is allowed, with the original inputs plus a generic correction instruction; invalid model output/validation inputs are not echoed into logs. Truncated or blocked responses fail without an unbounded repair loop. The combined maximum is **`GEMINI_MAX_RETRIES + 2` requests**, bounded further by the job deadline. A timeout cannot guarantee the remote service did not already process a request; retries may still incur additional billable usage.

Logs record a random operation ID, model/location/prompt version, attempt/repair indicators, per-attempt duration and timeout, outcome, HTTP status when known, exception class and available token counts. They exclude source text, model output, exception messages and provider bodies. Exceptions are translated to content-free codes: `llm_unavailable`, `llm_blocked`, `llm_invalid_output`, `analysis_timeout`, `persist_failed`, `internal_error` or safe PDF rejection codes.

## Supabase mapping without schema changes

The current live catalog was inspected read-only before implementation. No migration was needed; all existing CHECKs, composite owner/document FKs and RLS policies are retained.

- **documents:** actual hash, page count, visual-content flag, chosen/detected language, state/stage, type, letter/receipt dates, summary, warnings and completion timestamp.
- **obligations:** owner/document/local key, action mapped to `title`, description, required documents, consequence and literal deadline fields. `due_date` stays **NULL**. Deadlines with mentions use existing `unresolvable` plus an explicit `deadline_resolution_pending` warning; absent deadlines use `none`. This temporary state means resolution is deferred, not that a deterministic resolver has evaluated it.
- **evidence:** owner/document/obligation, page and quoted candidate text; always **`unverified`**, with **SQL NULL** boxes and match score. Nothing is labelled verified/page_only by this phase.
- **tasks/task_dependencies:** no rows created.

`documents.warnings` retains a compact `interpretation_metadata` entry for sender/reference, source-page types, OCR uncertainty markers and obligation conditions/payment text/ordinal confidence. These fields have no dedicated columns in the existing schema; this explicit mapping avoids silently dropping them or making unnecessary DDL changes. Full page transcriptions are not included. Numeric `obligations.confidence` remains NULL because an ordinal model label is not a calibrated probability. The analysis API exposes conditions/payment/confidence labels from this metadata.

The SQL JSON mapping explicitly uses `none_as_null=True` for absent `bounding_boxes`. PostgreSQL's constraint allows SQL NULL or an array; a JSON scalar `null` is a different value and is rejected.

## Background execution, admission and failure recovery

Defaults remain one uvicorn worker/Cloud Run instance, CPU always allocated, two in-process job slots, per-user five/global 200 UTC-day document counts, 180-second job/stale budget. Upload admission failures release their slot; background completion/failure/deletion releases it in `finally`. Active/failed/deleted rows cannot be overwritten into completed by a late result. A failed status write during a database outage is logged without contents; the subsequent status/analysis read applies the race-safe stale update after recovery.

Status polling expires only nonterminal rows with a non-null stage and old `updated_at`. It does not turn phase-one metadata-only records into failed jobs. Because a failed result can no longer satisfy the conditional processing write, a timed-out job cannot later resurrect itself.

In-process work is not durable. Restarts, deployments, client disconnects or native failures can lose bytes/work; there is no resumable PDF store, cancellation service or queue. Deletion during extraction/model execution prevents later persistence but cannot reliably cancel an already-issued billable request. A new upload creates a new record even for the same hash; there is no automatic retry/resubmission loop or undocumented deduplication guarantee. Daily counts and process slots are safeguards, not a complete cloud spending cap. Cloud Run private/public invocation remains a separate decision; this implementation does not publish the service.

## Tests, diagnostics and correction record

See the [complete 2026-11-08 validation record](phase-two-validation-2026-11-08.md) for merge-conflict repairs, the real Vertex request correction, reproducible commands and the distinction between historical and current test results.

Historical baseline for the initial phase-two implementation: **85 passed, nine PostgreSQL skips** without a disposable URL; **94 passed** with PostgreSQL; dependency consistency passed. Docker Desktop was initially stopped and was started for those disposable checks. The separate 2026-11-08 follow-up below did not rerun PostgreSQL or container verification.

New tests use all five actual PDF files for extraction/classification/rendering; synthetic human-authored interpretations exercise multimodal transport, Pydantic schemas and PostgreSQL/API persistence. These fixtures are **expected examples**, not captured model results. Assertions cover meaningful fixture content (dates, required documents, annex page, conditional IBAN requirement, withdrawn payment and hostile instruction handling), but a mocked response does not demonstrate that real Gemini obeys them.

The SDK serialization test uses the actual Google SDK with anonymous test credentials and a mocked request boundary. It checks Vertex JSON schema/system instruction serialization and the EU base URL without a network request. Other tests cover bounded retries/repair, malformed/encrypted/oversized PDFs, mixed/rotated pages, empty/complex inputs, memory-only multipart handling, authentication, ownership, quotas, stages, deadlines, cleanup, deletion races, rollback and no task creation.

Correction cycles:

1. The first PostgreSQL phase-two run reported five failures. A disposable-only SQL diagnostic isolated `evidence_bounding_boxes_check`: absent boxes were serialized as JSON null. Fix: preserve absence as SQL NULL in the ORM, retaining the constraint. The targeted/full PostgreSQL suite then passed, including atomic rollback.
2. A new SDK-boundary test incorrectly expected `locations/eu` in the SDK's relative request path. Inspection showed region routing is supplied by the client's EU base URL; the request path is publisher-relative at that boundary. The test was corrected to assert the actual EU base URL and publisher path, while keeping all production routing requirements. The focused SDK suite and regressions passed.

Final result: **179 ordinary tests passed, zero failed**, including disposable PostgreSQL, both locally and inside the Python 3.13.9 runtime image. Implemented domain/application statement and branch coverage is **100%**. Five billable cases are excluded; invoking them without authorization skips all five. The PowerShell 5.1 real-HTTP multipart/background/polling/ownership/cleanup smoke also passed with synthetic identities and mocked inference. Detailed commands and distinctions are recorded in [TESTING.md](TESTING.md#j-phase-two-upload-and-candidate-analysis). No existing phase-one assertion was weakened or removed to obtain a passing suite.

Five explicit live tests are in `tests/live/test_vertex_pdf.py`. Ordinary pytest excludes `live`; even an explicit `-m live` run skips without `EASYAMT_ALLOW_BILLABLE_TESTS=1`. With authorization, one case makes one fused request, zero transient retries and at most one schema repair; the five cases allow at most ten requests total, each at most 16,000 output tokens and a 120-second case budget. They use only synthetic PDFs, never write production records and assert both shape and a small expected-content contract. They are not a substitute for a real authenticated API/PostgreSQL acceptance test.

Follow-up verification on **2026-11-08** used authorized local ADC, `gemini-3.8-flash` and Vertex location `eu`. The full validation schema produced `400 INVALID_ARGUMENT` for all five PDFs; a basic connectivity request succeeded. After the generation-schema projection, the live run returned valid interpretations for all five PDFs: four tests passed and the fifth failed only because its review warnings were empty. Prompt `phase2-v2` explicitly requests warnings for cancelled payments and hostile AI instructions; rerunning only case five then passed (**1 passed, 4 deselected**). Thus each of the five synthetic cases passed live across those runs, including scan OCR and the hybrid annex. The final ordinary suite reported **167 passed, 16 PostgreSQL skips, 5 live deselections**; the focused phase-two suite reported **82 passed**. No assertion was weakened. These are local reader/provider checks, not a production deployment or real-user API/storage acceptance test.

## Files changed and phase-three boundary

- HTTP/config: `app/api/documents.py`, `problems.py`, `app/main.py`, `core/settings.py`, `schemas/api.py`, `.env.example`.
- Domain/application: `domain/entities.py`, `ports.py`, `errors.py`, `application/pipeline.py`, `application/stages/interpret.py`.
- Adapters: `infrastructure/pdf/pymupdf_reader.py`, `pdf/upload.py`, `llm/gemini_provider.py`, `llm/prompts.py`, `persistence/models.py`, `persistence/repositories.py`.
- Structured output/dependencies/build test configuration: `schemas/llm_output.py`, `requirements.txt`, `pyproject.toml`, `cloudbuild.yaml` (mount pytest configuration read-only so live tests are excluded in image checks).
- Tests: new reader/provider/pipeline/upload suites, `tests/fixtures/phase2_expected.py`, appended PostgreSQL phase-two cases, opt-in `tests/live/test_vertex_pdf.py`.
- Documentation: this file, README, TESTING, architecture/cloud-run/vertex notes and phase-one cross-reference.

Phase three still needs deterministic quote matching and verified boxes, deadline normalization/resolution, task planning and DAG/dependency sanitization. This phase creates neither verified evidence nor computed dates nor tasks. Real-user privacy/residency review and legal accuracy are not established by model connectivity. PyMuPDF's AGPL licensing remains subject to the SAD's review before commercial use.

Official implementation references: [Google Gen AI SDK](https://googleapis.github.io/python-genai/), [PyMuPDF page API](https://pymupdf.readthedocs.io/en/latest/page.html), [FastAPI background tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/).
