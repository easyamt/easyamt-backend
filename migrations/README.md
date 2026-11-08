# Supabase schema baseline

These are ordered manual SQL migrations, as required by SAD v1.3 ADR-008. Alembic and application-startup DDL remain deferred. The baseline was reconstructed from a read-only inspection of the actual Supabase catalog on **2026-11-07**, including the existing German-language amendment.

## Files and responsibilities

1. `001_init.sql`: the five existing tables, original column names/types/defaults, CHECK/unique/composite foreign-key constraints, indexes and `updated_at` triggers. It creates missing objects and preserves existing objects; it does not rename columns, recreate tables or replace an existing trigger function.
2. `002_rls.sql`: enable RLS and create missing owner-only **SELECT** policies for `authenticated`. This preserves the actual project's narrower policies, rather than introducing the SAD's broader FOR ALL example. Existing platform grants are retained; the file grants baseline read access to authenticated and administrative access to service_role. No user write policy is added.
3. `003_verify_schema.sql`: read-only compatibility checks for required column types/nullability/length/precision, validated constraint names/types, foreign-key and unique-key definitions, RLS, and the exact owner-policy set. PostgreSQL can deparse equivalent CHECK expressions differently after re-parsing; the verifier checks their presence/type, while the PostgreSQL tests exercise baseline behavior. It is a structural compatibility check, not a complete semantic audit of every CHECK, function, grant or index.

No file contains application records, credentials, DROP TABLE, destructive down migrations or data-clearing statements. The API maps only `public.documents`; other tables are included here to reproduce existing relationships and cascades, not to implement their business features.

## Existing EasyAmt project

**Application status:** the existing schema was already present before these files were created. Only `003_verify_schema.sql` was executed against the real project, in its explicit read-only transaction, and it passed. `001` and `002` have not been executed there by this implementation. Do not claim that the new numbered files represent the project's previously recorded migration history.

To adopt this baseline:

1. Confirm the project and database, obtain a backup through the normal Supabase backup/export procedure, and compare the catalog with this baseline.
2. In Supabase **SQL Editor**, run `003_verify_schema.sql` first. It does not read application records. Stop if it fails; prepare a new reviewed migration for the actual difference rather than dropping or coercing data.
3. For this already-compatible project, record an adoption of baseline `001`/`002` in your deployment/change log. There is no need to rerun table creation just to use the new endpoints.
4. If applying `001`/`002` to fill missing objects in another environment, review the differences first, run the files in order, then run `003`. Each file has its own transaction; a failure rolls back that file. A failure in `003` does not undo a previously committed file.
5. Record environment, date, operator, file names/commit and verification result. No migration-history table is silently added to production.

`CREATE ... IF NOT EXISTS` does not repair a differently defined existing object. The compatibility verifier must not be skipped. These files are safe to repeat for the **same baseline**, as tested with preserved sentinel data, but they are not a substitute for versioned migration discipline after later schema changes.

## Fresh Supabase project

1. Provision Supabase PostgreSQL/Auth through Supabase. Its `auth.users`, `auth.uid()` and `anon`, `authenticated`, `service_role` roles must already exist; these migrations do not create or manage Supabase Auth internals.
2. Run `001_init.sql`, then `002_rls.sql`, then `003_verify_schema.sql` in SQL Editor with an authorized administrative database identity.
3. Configure the backend's database secret for that environment. Do not run migrations on container startup or on ordinary HTTP requests.
4. Verify authenticated API operations with two synthetic users before releasing the environment.

The bootstrap in `tests/fixtures/postgres_bootstrap.sql` is only a minimal substitute for Supabase-managed objects inside a disposable PostgreSQL test database. **Never run it in a real Supabase project.**

## Future changes

The first appended change is now `004_chat_usage.sql`, adding only the chat owner/day counter, auth.users cascade and owner-only SELECT RLS. Apply it after `001`, `002` and `003`; it does not replace the read-only baseline verifier. The chat endpoint requires this table, but existing document endpoints do not. No messages or browser text are stored. See [chat migration and validation notes](../docs/document-chat.md). It was tested on disposable PostgreSQL and was applied to the Cloud Run production database on 2026-11-08 after explicit user authorization; see the production application record below.

Append `004_...sql` and later files for actual changes. Do not edit this baseline to rewrite deployed history, widen RLS policies implicitly, or rename the existing storage fields to API field names. The repository maps `current_stage` to API `stage` explicitly. Keep rollback/recovery and data-preservation instructions with each new migration.

Run the real PostgreSQL suite described in the root README. It creates a fresh baseline, repeats it with committed synthetic data, checks constraints/RLS, exercises cascades and proves API isolation under a role that bypasses RLS.

## Production application of 004 (2026-11-08)

Applied `004_chat_usage.sql` on 2026-11-08 at 13:52:55 UTC (08:52:55 America/Bogota), following explicit user authorization in the Codex session. Target: the database configured on ready Cloud Run revision `easyamt-backend-00018-bvh`, service `easyamt-backend`, project `gen-lang-client-0222987100`, region `europe-west3`.

The preflight confirmed `public.documents` existed and `public.chat_usage` was absent. Only migration 004 was executed, inside its transaction. The SQL file SHA-256 was `cb0b2da72bbf1babac08143e72c076c3778f248c80ad679736bf8cf34eb16aac`.

Verified before commit and again after commit: exactly the three expected non-null columns; the composite user/day primary key; nonnegative count constraint; the `auth.users` foreign key with delete cascade; enabled RLS; the authenticated owner-only SELECT policy; and required authenticated/service-role grants. The schema check used the ready revision's configured connection, with the credential kept in memory. No document or conversation content was read or modified.

After application, `/health` and `/ready` both returned HTTP 200. No redeployment or paid model request was performed. A new authenticated chat question remains the end-to-end confirmation; the missing-table cause of `database_unavailable` is corrected.

The detailed execution record (timestamp, target, revision, migration hash and schema checks) is stored locally at `tmp/chat-validation/production-004-application.json`, without credentials.
