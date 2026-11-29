# Unit 10 — Approval Workflow UI & Durable Execution Boundary

## Objective

Complete and verify the dual-custody approval workflow (`FR-ORC-005`, `FR-WS-005`, `BR-ORC-07`, `RBAC-02`, `FR-TOOL-001..009`) across backend persistence, tool gateway boundary, and Supervisor Workspace UI so granted approvals never imply execution unless verified execution actually succeeds.

## Lifecycle States

Every approval row exposes an explicit derived `effective_state` alongside `decision` and `execution_status`:

1. `PENDING` — `decision is None` and `now < expires_at`.
2. `EXPIRED` — `decision is None` and `now >= expires_at`.
3. `DENIED` — `decision == "DENIED"`.
4. `GRANTED_AWAITING_EXECUTION` — `decision == "GRANTED"`, `execution_status == "NOT_EXECUTED"`, and `now < expires_at`.
5. `GRANTED_EXPIRED` — `decision == "GRANTED"`, `execution_status != "EXECUTED"`, and `now >= expires_at`.
6. `EXECUTED` — `decision == "GRANTED"` and `execution_status == "EXECUTED"`.
7. `EXECUTION_FAILED` — `decision == "GRANTED"` and `execution_status == "FAILED"`.

## Security & Execution Invariants

- **RBAC-02 Self-Approval Prohibited:** `requested_by == approver_id` is rejected by `assert_not_self_approval` (`401`/`403` `E_UNAUTHORISED`) and guarded in the UI.
- **Human Dual-Custody Authority:** `POST /v1/approvals/{aid}/decide` and `POST /v1/approvals/{aid}/execute` require `require_human_perm("tool.invoke_write_sensitive")` (`supervisor`). Service tokens and non-supervisor roles are rejected.
- **Prohibited Tools Blocked:** Requests or executions referencing `tool_gateway.PROHIBITED` (e.g., `execute_refund`, `transfer_funds`) fail closed with `403` `E_PROHIBITED`.
- **Immutable Arguments & Canonical Hash (`BR-ORC-07`):** `arguments_hash` is computed over canonical JSON (`json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`). Any argument modification or hash mismatch during `POST /v1/approvals/{aid}/execute` or `POST /v1/tools/invoke` fails with `409` `E_APPROVAL_ARGS_MISMATCH`.
- **Truthful Execution Boundary:** Approving (`GRANTED`) records `execution_status = "NOT_EXECUTED"`. Execution happens only when `POST /v1/approvals/{aid}/execute` (or `POST /v1/tools/invoke` with matching `approval_id`) actually executes and succeeds (`execution_status = "EXECUTED"`). Upstream errors record `execution_status = "FAILED"`, store `execution_error`, emit `approval.execution_failed`, and return an error without claiming success.
- **No Replay Execution:** Already-`EXECUTED` approvals reject repeat execution with `409` `E_CONFLICT` (`APPROVAL.ALREADY_EXECUTED`).
- **Tenant Scoping & Audit Trail:** Every request, decision, blocked execution, failure, and successful execution emits a tenant-scoped audit event (`ctx["tenant_id"]`) linked by `approval_id` and `correlation_id`. Cross-tenant reads, decisions, or executions return `404` `E_NOT_FOUND`.

## Schema Compatibility

- Added durable execution columns to `approval` (`execution_status`, `executed_by`, `executed_at`, `execution_result`, `execution_error`, `execution_correlation_id`) in `app/modules/models.py`.
- Added Alembic forward migration `alembic/versions/0004_approval_execution.py` and idempotent startup helper `ensure_approval_execution_columns(engine)` so pre-existing local SQLite or PostgreSQL databases upgrade safely without data loss.

## Verification Criteria

- Backend tests (`tests/test_unit10_approvals.py`) and existing regression suites pass with 0 failures.
- Frontend workspace source-contract tests (`web-workspace/tests/approval-workflow.test.js` + `test:workspace`) and Vite production build pass cleanly.
