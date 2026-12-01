# Unit 14 — Administration and Audit Workspace

## Objective
Provide a dedicated, least-privilege **System Administration** workspace (`/admin`, role `admin`) and an upgraded **Audit Trail & Compliance** workspace (`/supervisor/audit`, permission `audit.read`) that strictly enforce RBAC-05 (administrators cannot read unmasked conversation content or PII), never expose secrets in API responses, validate and audit configuration/tool-registry mutations, and expose hash-chain integrity verification.

## Scope
1. **Backend Administration Service (`app/modules/admin_service.py`)**:
   - **Secret-safe System & Integration Overview** (`get_overview`, `get_config`, `update_config`): reports environment profile, database dialect, LLM provider/model (boolean `api_key_configured` only — never raw secret), Email SMTP host/port/from, dev-auth flags, and runtime operational toggles (`maintenance_banner`, `default_sla_warning_pct`, `max_tool_timeout_ms`, `email_outbound_enabled`). Never returns `JWT_SIGNING_KEY`, `LLM_API_KEY`, `SERVICE_TOKEN_KEYS`, `DATABASE_URL` credentials, or passwords.
   - **Tool Registry Management** (`list_tools`, `update_tool`): exposes `tool_gateway.REGISTRY`, `tool_gateway.PROHIBITED`, and live circuit breaker states (`open`/`closed`). Supports audited updates to `timeout_ms` (bounded 500–30000 ms), `approval` flag, and `circuit_open` (manual circuit breaker toggle) while strictly blocking edits to `PROHIBITED` tools.
   - **Role & Permission Matrix** (`list_roles`): exposes `rbac.ROLE_PERMS` with explicit RBAC-05 boundary metadata (showing which roles have conversation/PII access vs administrative-only roles).
2. **Backend Audit Extensions (`app/core/audit.py` & `app/main.py`)**:
   - `audit.recent(tenant_id, limit=50, action=None)` for chronological recent audit events scoped to tenant.
   - `GET /v1/audit/recent` and `GET /v1/audit/verify` gated by `require_perm("audit.read")`.
   - `GET /v1/admin/overview` (`config.manage`), `GET /v1/admin/tools` & `PATCH /v1/admin/tools/{tool_name}` (`tool.registry_manage`), `GET /v1/admin/roles` (`user.manage`), `GET /v1/admin/config` & `PATCH /v1/admin/config` (`config.manage`), all restricted to human principals (`require_human_perm`).
   - All admin mutations emit append-only audit events (`admin.tool.updated`, `admin.config.updated`) with before/after snapshots (secret-free).
3. **Frontend Workspaces**:
   - New `web-workspace/src/pages/workspace/Admin.jsx` wired to `/admin` in `routes.js` and `App.jsx` with 3 clean tabs: **Tool Registry & Guardrails**, **Role & Matriks Izin**, and **Konfigurasi & Integrasi Aman**.
   - Upgraded `web-workspace/src/pages/workspace/Audit.jsx` with tenant recent audit table, one-click hash-chain integrity verification (`verify_chain`), and human-friendly Correlation ID tracer with collapsible raw JSON.

## Verification
- Backend tests (`tests/test_unit14_admin_audit.py`): role authorization (`admin` allowed on `/v1/admin/*`; `customer`/`cs_agent`/`supervisor`/`management`/`qa_analyst` denied), RBAC-05 verification (`admin` denied on `/v1/workspace/conversations/*` and `/v1/audit/*`), secret-safe payload assertions (no API keys/JWT keys/passwords leaked), tool registry update + prohibited tool rejection + audit emission, config validation + audit emission, and audit recent/verify hash-chain checks.
- Core regression tests: `tests/test_agent_graph.py`, `tests/test_customer_complaints.py`.
- Frontend build (`npm --prefix web-workspace run build`) and workspace tests (`web-workspace/tests/admin-audit.test.js` + existing suite).
