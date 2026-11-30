# Unit 13 — Management Metrics and Reporting

## Objective
Deliver a transparent, database-backed Management Metrics & Reporting workspace for authorized roles (`analytics.read`: `management`, `supervisor`) covering persisted conversations, AI handling/containment, cases, tickets, SLA attainment, handoffs, resolution, and QA summaries with explicit metric definitions, denominators, time-window filtering, empty states, and filter-matched CSV export.

## Scope
1. **Backend Analytics Service (`app/modules/analytics_db.py`)**:
   - Consistent tenant-scoped time-window filtering (`days: int | None`, `date_from`, `date_to`) applied to `CaseRow.logged_at`, `TicketRow.created_at`, `SlaRecordRow.started_at`, `HandoffRow.queued_at`, `ConversationRow.created_at`, and `QaReviewRow.created_at`.
   - New `conversations_summary(db, tenant_id, window)` metric block measuring persisted `ConversationRow`: total conversations, AI-contained count/rate (conversations without any `HandoffRow`), handed-off count/rate, channel breakdown (`origin_channel`), and status breakdown.
   - New `overview(db, tenant_id, days, date_from, date_to)` unified management report combining `operational`, `conversations`, `resolution`, `handoff`, `driver_tree`, `qa`, plus a complete `metric_definitions` catalog (formula, denominator, persisted source table, time range) and `window` metadata.
   - Truthful denominators: when `sla_started == 0`, `sla_attainment_ratio` is `None` (never fabricated as `1.0`); when `conversations_total == 0`, `ai_containment_rate` is `None`; when `handoff_total == 0`, `complete_rate` is `None`.
   - Filter-matched CSV export (`export_rows(db, tenant_id, kind, window)`) supporting `cases`, `handoffs`, `conversations`, and `summary` with formula-injection neutralization (`to_csv`).
2. **Backend API (`app/main.py`)**:
   - `GET /v1/analytics/overview` (new unified endpoint with `days`, `date_from`, `date_to`) gated by `require_perm("analytics.read")`.
   - Backward-compatible query params (`days`, `date_from`, `date_to`) on existing `/v1/analytics/operational`, `/v1/analytics/driver-tree`, `/v1/analytics/resolution`, `/v1/analytics/handoff`, `/v1/analytics/qa`, and `/v1/analytics/export.csv`.
   - Audit event `analytics.export` emitted on CSV export.
3. **Frontend Management Dashboard (`web-workspace/src/pages/workspace/Analytics.jsx`)**:
   - Time-window selector (`7 Hari`, `30 Hari`, `90 Hari`, `Semua Waktu`) that refreshes all metrics and applies to CSV export.
   - Executive KPI cards with truthful denominators and empty-state indicators (no fabricated values).
   - AI Handling & Channel Distribution card, Driver Tree table, and Human-readable Handoff Reasons table (replacing raw `<Json data={d.ho} />`).
   - Collapsible *"Definisi, Denominator & Sumber Metrik (Audit)"* section so non-technical managers see a clean dashboard while every metric's provenance remains inspectable.
   - Export buttons (`Export CSV Kasus`, `Export CSV Handoff`, `Export CSV Percakapan`, `Export Ringkasan KPI`).

## Verification
- Backend unit/API tests (`tests/test_unit13_management_metrics.py`): role authorization (`management`/`supervisor` allowed, `customer`/`cs_agent`/`admin`/`qa_analyst` denied), tenant isolation, time-window filtering, truthful empty-state denominators, AI containment calculation, and filter-matched CSV export.
- Core regression tests: `tests/test_agent_graph.py`, `tests/test_customer_complaints.py`.
- Frontend build (`npm --prefix web-workspace run build`) and workspace tests (`web-workspace/tests/management-metrics.test.js` + existing suite).
