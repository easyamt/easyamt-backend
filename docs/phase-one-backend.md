# Phase one: Supabase authentication and document records

Historical phase-one scope below is retained for compatibility. [Phase two](phase-two-backend.md) now adds separate PDF upload/status/analysis routes without replacing the JSON metadata endpoint. Statements about deferred PDF processing describe the original phase-one delivery; current processing/testing behavior is documented in phase two and [TESTING.md](TESTING.md).

Implemented on 2026-11-07 against SAD v1.3's layering, `/v1` routes, manual SQL migrations and owner-scoped repositories. This document records the bounded phase-one contract; the SAD's eventual PDF submission/analysis contract remains deferred. These source changes have not been pushed or deployed by this implementation.

## Scope and API contract

Every document operation requires `Authorization: Bearer <Supabase user access token>`.

- `POST /v1/documents`: JSON metadata creation; `201 Created`, document representation and `Location` header.
- `GET /v1/documents?limit=20&offset=0`: `200` array of the current user's document records. `limit` is 1..100, offset is nonnegative; order is `created_at DESC, id DESC`.
- `GET /v1/documents/{document_id}`: `200` document representation, or `404` for both an absent ID and another user's record.
- `DELETE /v1/documents/{document_id}`: `204` with no body; the existing database FKs cascade to dependent rows. An absent/foreign/already-deleted document returns `404`.

Creation example:

```json
{
  "file_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "output_language": "en",
  "receipt_date": "2026-11-07"
}
```

Only the lowercase 64-character hash is required. `output_language` is optional (`en`, `de`, `es`), defaulting to the injected `DEFAULT_OUTPUT_LANGUAGE`; `receipt_date` is optional/null. All other input fields are forbidden, including `user_id`, `id`, `status`, pipeline stage/results, page count and original filename. Ownership comes exclusively from the verified JWT subject. The hash is a client assertion in this phase; no PDF bytes are received to verify it. Duplicate hashes are permitted by the existing schema and no deduplication behavior is invented.

Responses expose metadata/status fields from `documents`: ID, hash, output language, status, `stage`, error code, type/language/page information, dates, summary, warnings and timestamps. They omit the internal `user_id`. `current_stage` is mapped to `stage`; timestamps are serialized as UTC. Existing completed records can be read, but nested obligations/evidence/tasks are not part of this phase-one representation.

New rows use the existing `queued` default with null stage/results and empty warnings. **No job is scheduled and queued records do not progress automatically.** JSON creation returns 201 instead of pretending to accept asynchronous work with 202. The eventual multipart PDF upload, 202 status/polling, results detail and other SAD routes require a separately reviewed contract extension; they are not silently implemented here. There is no PDF extraction, OCR, Gemini invocation, evidence processing, deadline calculation, task planning, account deletion or PATCH endpoint in this phase.

## Authentication decisions

The real project's public JWKS advertised ES256/P-256. The infrastructure adapter uses pinned `PyJWT[crypto]` and only allows ES256 or RS256 public-key signatures. It derives the issuer and JWKS URL from trusted `SUPABASE_URL`, never from `iss`, `jku` or other untrusted token URLs. It checks key ID/algorithm, cryptographic signature, exact issuer, configured audience, expiration and UUID subject. `exp`, `iss`, `aud`, `sub` are required; supplied `iat`/`nbf` are validated as well. The role must be `authenticated`; anonymous API credentials and service-role credentials are not user login tokens.

JWKS is fetched lazily with a bounded timeout and a five-minute cache; an unknown key ID causes the library to refresh once for rotation. Per-key indefinite caching is disabled. Rejection of HS256/unsigned tokens is intentional: this project is asymmetric and does not need a new shared JWT secret. Legacy-project support would require a separate explicit decision. Google ADC credentials and the Supabase backend secret are never used to validate user JWTs.

The adapter is stateless: valid access tokens can remain accepted until expiry, including after sign-out, according to the token's lifetime. Immediate per-request session revocation checks and refresh-token handling are not implemented in FastAPI; Supabase/frontend own the login/refresh flow. Do not treat this API as a password or refresh-token endpoint.

Configuration, with defaults in `.env.example`:

```dotenv
SUPABASE_URL=https://PROJECT_REF.supabase.co
SUPABASE_JWT_AUDIENCE=authenticated
SUPABASE_JWKS_TIMEOUT_SECONDS=5
SUPABASE_JWKS_CACHE_SECONDS=300
```

Issuer: `SUPABASE_URL/auth/v1`. JWKS: `SUPABASE_URL/auth/v1/.well-known/jwks.json`. Production requires an HTTPS project origin; development/tests can use a loopback HTTP Supabase instance. Missing configuration fails closed with 503 on protected routes; health probes do not fetch keys. Cloud Run can keep the three defaults, or configure them as ordinary environment variables. No additional secret is required.

## Authorization, persistence and errors

The inspected database login is `postgres` with BYPASSRLS. Every repository method therefore requires `user_id`, and every SELECT/DELETE includes the owner predicate. INSERT receives the owner from the authenticated use case; clients cannot supply it. DELETE is one owner-scoped SQL statement, avoiding a separate unscoped delete after an ownership check.

The existing `public.documents` schema is mapped without startup `create_all`, automatic migrations or Auth ORM management. Domain/application depend on protocols and plain values, not FastAPI, SQLAlchemy or JWT imports. The composition root injects concrete adapters. A request opens a synchronous transaction which commits before its route returns; failures roll back and close the session. The original `current_stage` name, database defaults, cascades and table relationships remain intact.

Expected failures use `application/problem+json`, stable `code`, status/detail and generated `request_id` (also `X-Request-ID`). Missing/invalid tokens return 401 with `WWW-Authenticate: Bearer`; absent/foreign documents return indistinguishable 404 responses; invalid JSON/body/query/UUID fields return 422; missing/unreachable key verification or database failures return safe 503 responses with `Retry-After: 5`. Validation errors do not echo submitted values, and raw tokens/driver diagnostics are not returned. `Location` and `X-Request-ID` are exposed through the existing CORS allowlist.

The database's owner-only SELECT RLS policies are preserved. No authenticated-user write policies are added. See [migration adoption instructions](../migrations/README.md) for reproducing all five existing tables without recreating production data.

## Files changed for this phase

- `app/main.py`: compose token verifier, error handlers and document router; preserve health/readiness and production docs behavior.
- `app/core/settings.py`, `.env.example`: JWT audience/JWKS timing settings and trusted Supabase origin validation.
- `app/api/deps.py`, `documents.py`, `problems.py`: bearer authentication, transactions, CRUD routes and problem responses.
- `app/schemas/api.py`: restricted creation body, metadata response and problem schema.
- `app/domain/entities.py`, `ports.py`, `errors.py`: identity/document values, scoped contracts and typed errors.
- `app/application/use_cases.py`: document creation/read/list/delete behavior through the repository port.
- `app/infrastructure/auth/supabase.py`: signature/claims verification and bounded JWKS access.
- `app/infrastructure/persistence/models.py`, `repositories.py`, `session.py`: existing-table mapping, scoped queries and transaction handling.
- `migrations/001_init.sql`, `002_rls.sql`, `003_verify_schema.sql`, `README.md`: catalog-derived baseline and adoption/verification procedure.
- `requirements.txt`, `pyproject.toml`: pinned PyJWT/coverage and the domain/application branch-coverage gate.
- `tests/conftest.py`, `tests/integration/test_document_api.py`, `test_postgres_documents.py`, `tests/unit/test_supabase_auth.py`, `test_architecture_boundaries.py`, `tests/fixtures/postgres_bootstrap.sql`: signed-token, API, database, migration and dependency-boundary checks.
- `.github/workflows/ci.yml`: disposable PostgreSQL service and coverage checks in GitHub CI.
- `README.md`, `docs/architecture.md`, `docs/cloud-run.md`, `docs/database-review.md`, `docs/database-inspection.json`: current implementation/configuration/schema documentation.

Existing uncommitted deployment/Vertex/SAD work was retained. The SAD PDF/LaTeX, Google IAM, production invocation policy and production schema were not changed by this phase.

## Validation and release boundary

Tests use generated synthetic ES256/RS256 keys and mocked JWKS transport, not mocked signature validation. Fast API tests execute real SQL through SQLite; the opt-in PostgreSQL suite applies the actual migrations in an isolated `*_test` database and exercises privileged-role ownership isolation, cascades, RLS, constraints and repeatable baselines with preserved data. It never falls back to `DATABASE_URL`. GitHub CI supplies the disposable database; the Cloud Build container's existing hermetic suite skips the opt-in PostgreSQL tests when that dedicated variable is absent.

Domain/application coverage includes branch coverage with a 100% gate for implemented code; empty future-stage modules do not demonstrate pipeline implementation. No test calls Gemini, sends an email, creates a real Supabase account or writes to production application tables. The real project's catalog and JWKS were inspected, and migration 003's explicit read-only checks passed against that schema. Synthetic test identities are accepted by injected test key transport only; no test signing key exists in runtime code or configuration.

Recorded validation results for this implementation:

- **94 tests passed** locally with disposable PostgreSQL 17.11.
- **94 tests passed inside the built Python 3.13.9 runtime image**, using the same disposable PostgreSQL and read-only test/migration/config mounts.
- **100% statement and branch coverage** for the implemented domain/application code in that image; coverage excludes no implemented branch. Future empty modules remain empty.
- The hermetic image run without a PostgreSQL URL passed **85 tests**, with **nine explicitly skipped PostgreSQL tests**.
- Docker image build, `pip check`, Python compilation, dependency-boundary checks, Markdown links, embedded Python/PowerShell syntax, YAML parsing and private-credential exclusion checks passed.
- Production schema compatibility passed the explicit read-only migration 003 verification. No DDL or synthetic production records were created.

A complete end-to-end sign-in with a real synthetic Supabase user session and the newly released Cloud Run revision remains a release verification step; generated-key tests are not represented as that production login test.

Release these changes through the reviewed main-branch workflow, inspect the built revision and test with a real synthetic Supabase user session. Cloud Run stays private until a separate access decision. For a private service, a Google invoker token and the Supabase bearer token are separate: an authorized tester can use `X-Serverless-Authorization: Bearer <Google identity token>` alongside `Authorization: Bearer <Supabase access token>`. Do not publish paid endpoints before quotas and user controls for that later phase are implemented.

Official references: [Supabase JWTs](https://supabase.com/docs/guides/auth/jwts), [Supabase RLS](https://supabase.com/docs/guides/database/postgres/row-level-security), [PyJWT claims/JWKS](https://pyjwt.readthedocs.io/en/stable/usage.html), [Cloud Run's separate invocation header](https://docs.cloud.google.com/run/docs/authenticating/service-to-service).
