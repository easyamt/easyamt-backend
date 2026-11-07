# Architecture blueprint
Source: SAD v1.1, Appendix A (pages 38-39) supersedes conflicting v1.0 sections and the old configuration guide.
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
8. Configure Render WIF, Supabase, Vertex AI billing and keep-alive.

No migrations have been applied. Readiness deliberately returns 503 until the database adapter exists.

## Vertex AI amendment (ADR-017)
Gemini remains the model family; Vertex AI is the Google Cloud access service.
The LLMProvider boundary and domain/application design remain the same.
Developer API keys are removed from settings. Vertex mode is enforced.
Project, EU location and model are explicit configuration, without guessed defaults.
Authentication uses ADC: developer OAuth locally; Render OIDC -> Google STS -> short-lived credentials in production.
Render WIF configuration is external infrastructure, not application token-exchange code.
See [Vertex setup](vertex-ai.md). No live cloud connection or credit eligibility has been verified.
The appendix mentions a Developer API fallback, but it is not enabled because the project explicitly requires Vertex AI.
