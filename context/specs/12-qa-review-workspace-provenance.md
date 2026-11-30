# Unit 12 — QA Review Workspace & Evaluation Provenance

## Objective

Upgrade the QA subsystem (`FR-QA-001..007`, `BR-QA-01`) into an evidence-backed review workbench where QA Analysts can sample eligible cases, inspect the linked source conversation transcript and tool calls, cite verified message evidence in scores and findings, manage finding lifecycle statuses, and inspect real metrics with explicit source and denominator definitions.

## Data Model & Provenance

- **`qa_sample`:** adds `tenant_id` so sampling runs are strictly tenant-isolated and auditable.
- **`qa_review`:** adds `conversation_id` (linked from `case_tbl.origin_conversation_id`), `status` (`COMPLETED` or `AUTO_FAILED`), `evidence_refs` (JSON `{message_ids, tool_call_ids, notes}`), and `notes`.
- **`qa_finding`:** adds `conversation_id`, `evidence_refs`, and `resolution_note`; supports explicit status transitions (`OPEN` → `IN_PROGRESS` → `RESOLVED` → `CLOSED`).
- **Schema compatibility:** Alembic forward migration `alembic/versions/0005_qa_provenance.py` plus idempotent startup helper `QaDb.ensure_qa_provenance_columns(engine)`.

## Security & Provenance Invariants

- **Role Restriction:** All QA workspace mutation & evidence endpoints require `require_human_perm("qa.review")` (`qa_analyst`). Non-QA roles (`customer`, `cs_agent`, `supervisor`, `admin`, `management`) and service tokens are rejected (`403`).
- **No Fabricated Scores:** Scoring requires valid dimensions in `SCORE_FIELDS` (`0..10`) and rejects empty score payloads when `auto_fail` is not set (`400 E_VALIDATION`). Auto-fail sets `total = 0` and `status = "AUTO_FAILED"`.
- **Verified Evidence Mapping:** Any `message_id` cited in `evidence_refs.message_ids` is validated against the case's `origin_conversation_id`; citing a nonexistent or cross-conversation message fails with `400 E_VALIDATION` (`QA.EVIDENCE_INVALID`).
- **Tenant Isolation:** Queue, evidence inspection, sample history, review list/detail, findings list/update, summary metrics, and audit records strictly enforce `ctx["tenant_id"]`.
- **Explicit Metric Definitions:** `GET /v1/qa/summary` (accessible to `qa.review`) and `GET /v1/analytics/qa` return real persisted aggregates with `n`, `eligible_cases`, `reviewed_cases`, `coverage_ratio`, `avg_total`, `max_total` (`80`), `auto_fail_rate`, `by_field`, and explicit `definitions` (formula, denominator, source).

## Verification

- Backend tests: `tests/test_unit12_qa_workspace.py`, `tests/test_agent_graph.py`, `tests/test_customer_complaints.py`, `tests/test_security_auth.py`.
- Frontend tests & build: `web-workspace/tests/qa-workspace.test.js`, `npm run test:workspace`, and `npm run build`.
