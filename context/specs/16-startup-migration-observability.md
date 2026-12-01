# Unit 16 — Startup, Migration, Dependency, and Observability Hardening

## Objective
Harden application bootstrap, Alembic migration continuity, dependency bounds, and health/readiness/logging observability so that production startup never silently mutates database schema, readiness accurately reflects dependency failures (HTTP 503), settings validate deterministically, and logs preserve correlation IDs without leaking secrets.

## Scope
1. **Alembic Single-Head Migration (`alembic/versions/0006_durable_workers_and_sla_width.py`)**:
   - Chains from `0005_qa_provenance`.
   - Creates `notification_delivery` and `worker_run` tables (Unit 15) and widens `sla_event.computed_from` to `VARCHAR(64)`.
2. **Startup Lifecycle & Settings Validation (`app/core/startup.py` & `app/main.py`)**:
   - `should_auto_create_schema()`: respects `AUTO_CREATE_SCHEMA` env var; defaults to `True` only when `ENVIRONMENT=development` (or SQLite test DB), and `False` in `staging`/`production` so production never silently runs `create_all` on import.
   - `validate_runtime_settings()`: validates `JWT_SIGNING_KEY` (>= 32 chars), `JWT_ISSUER`, `JWT_AUDIENCE`, `LLM_PROVIDER` (`stub`/`gemini`), and forbids `DEV_*_AUTH_ENABLED=true` outside `development`.
   - `redact_log_fields(payload)`: recursively redacts sensitive keys (`password`, `secret`, `token`, `api_key`, `authorization`, `signing_key`) for structured operational logging with `correlation_id`.
3. **Truthful `/healthz` & `/readyz` (`app/main.py`)**:
   - `/healthz`: lightweight liveness probe (`status: ok`, `environment`, `correlation_id`).
   - `/readyz`: probes live DB connectivity (`SELECT 1`), evaluates `validate_runtime_settings()`, reports structured checks (`database`, `settings`, `llm_provider`, `smtp_configured`), and returns HTTP `503` whenever a critical check fails.
4. **Reviewed Dependency Constraints (`requirements.txt`)**:
   - Adds missing direct runtime dependencies (`langgraph`, `pypdf`, `python-dotenv`, `alembic`) and bounds unpinned packages with safe major-version ranges.

## Verification
- `tests/test_unit16_startup_observability.py`: verifies single-head Alembic migration chain (`0001`..`0006`), `should_auto_create_schema()` behavior across `development`/`production` and explicit overrides, `validate_runtime_settings()`, `redact_log_fields()`, `/healthz` 200, `/readyz` 200 when healthy and 503 when DB probe fails.
- Core regression suite: `tests/test_agent_graph.py`, `tests/test_customer_complaints.py`.
