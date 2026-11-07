# Live database review - 2026-11-08
Read-only catalog inspection; no application records read and no schema changes applied.
Connection through DATABASE_URL succeeded with SELECT 1.

## Confirmed
- All five application tables exist with RLS enabled.
- Composite foreign keys enforce consistent owner/document relationships.
- User/document deletion cascades exist; optional task obligation uses SET NULL (obligation_id).
- Relative deadline check already requires a non-null positive amount.
- updated_at triggers exist for documents, obligations and tasks; function bodies were not audited.
- Self-dependencies are forbidden; completion status/date consistency is enforced.
- Original filenames are not stored.

## Pending decisions and changes
- output_language still permits only es/en; add de in a reviewed migration.
- Policies are owner-only SELECT for authenticated, not FOR ALL as in the supplied 002 script. Keep this restriction: writes are intended through the backend, whose privileged role must enforce user_id. Behavioral isolation tests remain pending.
- Numeric confidence needs a documented contract mapping; do not invent probability semantics.
- Keep existing names and map them in the persistence adapter: current_stage/stage, page_number/page, bounding_boxes/boxes, sort_order/position, verification_status/verification, is_completed/todo-or-done.
- match_score 0..1 can map explicitly to API 0..100.
- The SAD status/updated_at watchdog index is absent; evaluate with the watchdog implementation.
- Migration history must capture actual changes beyond supplied 001/002. Catalog snapshot is evidence, not a runnable migration.

See database-inspection.json for constraints, columns, indexes, policies and trigger names.
Readiness checks connectivity only, not schema compatibility, RLS isolation or Vertex availability.
