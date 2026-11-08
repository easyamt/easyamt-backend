# Database review - 2026-11-07

The live catalog was re-inspected for phase one using read-only metadata queries. No application records were read, no production schema DDL was applied, and no production CRUD test records were created.

## Confirmed state

- All five application tables exist with RLS enabled: documents, obligations, evidence, tasks and task_dependencies.
- The configured SQL login is postgres with BYPASSRLS. Application ownership checks are mandatory, independent of RLS.
- Owner-only SELECT policies target authenticated and compare user_id with auth.uid(). They have not been widened to FOR ALL.
- Composite foreign keys enforce owner/document consistency. Document/user deletion cascades; deleting an obligation sets only a linked task's obligation_id to null.
- documents.output_language already accepts en/de/es. The previous review's language restriction is obsolete.
- Hash, page count, relative/absolute deadline, completion consistency and no-self-dependency checks exist.
- updated_at triggers exist for documents/obligations/tasks. The inspected set_updated_at function sets NEW.updated_at to NOW().
- Original filenames and PDF bytes are not stored in these tables.

## Phase-one implementation and schema adoption

The backend now maps the actual public.documents columns and implements owner-scoped create/list/get/delete. current_stage maps to the API's stage field. User ownership is supplied by verified JWT identity; client ownership/status/results fields are rejected. Existing table names and relationships are retained.

Catalog-derived migrations 001/002 reconstruct the five-table baseline and current SELECT-only RLS policies. They have not been newly executed on production. Migration 003 performs read-only structural compatibility checks and passed against the live project. See [migration adoption instructions](../migrations/README.md); the files do not invent the project's historical migration execution record.

The disposable PostgreSQL tests reconstruct/reapply the baseline with preserved synthetic data, exercise cascades and constraints, test authenticated-role RLS, and prove that the API cannot read/delete another user's document even under a role that bypasses RLS.

## Deferred work

Phase-four follow-up: existing tasks/task_dependencies columns and composite FKs are mapped without DDL. Result completion writes all five tables atomically; task state and anchor changes serialize through an owned document row lock. Task local IDs and original indices are stored as document metadata because tasks has no local_key column. No blocked value is persisted. See [phase-four report](phase-four-backend.md) for rollback, isolation and graph tests.

Phase-three follow-up: the existing evidence/deadline columns and constraints support the implementation without DDL. The adapter now maps verification/coordinates and explicitly converts SQL match_score 0..1 to API 0..100; it persists resolved deadlines/anchor dates. Owner-scoped PATCH recalculation, rollback and fuzzy score conversion passed with disposable PostgreSQL. See [phase-three validation](phase-three-backend.md). This follow-up did not reinspect or mutate production records.

- Numeric confidence still needs an explicit domain/API contract; it is not automatically a calibrated probability.
- Preserve the implemented mappings page_number/page, bounding_boxes/boxes, sort_order/position, verification_status/verification and is_completed/todo-or-done when changing adapters.
- The implemented match_score conversion must be preserved when adapters change.
- The proposed status/updated_at watchdog index is absent and remains deferred with watchdog implementation.
- Complete function/grant audits and production session/invocation release verification remain separate work.

The [catalog snapshot](database-inspection.json) contains schema metadata only. Readiness checks connectivity, not full schema compatibility, user isolation or Vertex availability.
