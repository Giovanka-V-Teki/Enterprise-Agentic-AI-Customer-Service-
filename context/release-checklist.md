# EAICS Release Verification Checklist (Unit 17)

Use this repeatable checklist before tagging or presenting a release build.

## 1. Environment & Startup Checks
- [ ] `.env` configured from `.env.example` (never commit `.env`).
- [ ] `GET /healthz` returns `200 OK` with `status: "ok"` and `correlation_id`.
- [ ] `GET /readyz` returns `200 OK` with `status: "ready"`, `checks.database: "ok"`, `checks.settings: "ok"` (and `503` if DB or settings fail).
- [ ] Alembic migration chain is single-head (`0001` → `0006`).

## 2. Backend Automated Verification (Clean Temp SQLite DB)
```powershell
$env:DATABASE_URL="sqlite:///./_release_verify.db"
python -m pytest tests/test_agent_graph.py tests/test_customer_complaints.py tests/test_sla_outbox.py tests/test_unit10_approvals.py tests/test_unit11_knowledge_lifecycle.py tests/test_unit12_qa_workspace.py tests/test_unit13_management_metrics.py tests/test_unit14_admin_audit.py tests/test_unit15_durable_workers.py tests/test_unit16_startup_observability.py tests/test_unit17_e2e_release.py -v
Remove-Item -Force -ErrorAction SilentlyContinue _release_verify.db
```

## 3. Frontend Production Build & Accessibility/Workspace Suite
```powershell
npm --prefix web-workspace run build
npm --prefix web-workspace run test:workspace
```

## 4. One-Command Verification Runner
```powershell
python scripts/verify_release.py
```

## 5. Role Journey Sign-Off Matrix
| Role | Primary Route | Verified Capabilities |
| :--- | :--- | :--- |
| `customer` | `/customer/chat`, `/customer/requests` | AI LangGraph chat, complaint submission, SLA tracking, strict tenant/customer isolation |
| `cs_agent` | `/agent/queue`, `/agent/conversations`, `/agent/email` | Queue accept, handoff package, replies, email inbox, case/ticket linking |
| `complaint_officer` | `/complaints` | Complaint adjudication, case review, evidence & closure |
| `supervisor` | `/supervisor/approvals`, `/supervisor/sla`, `/supervisor/audit` | Dual-custody approvals, SLA/worker/DLQ controls, truthful notifications, hash-chain audit |
| `knowledge_manager` | `/knowledge` | Document ingest/archive/restore, article lifecycle (`DRAFT → PUBLISHED`), retrieval test |
| `qa_analyst` | `/qa` | Sampling, evidence-cited rubric reviews, finding tracking |
| `management` | `/management` | Time-windowed KPIs, AI containment, truthful denominators, filter-matched CSV export |
| `admin` | `/admin` | Secret-safe overview/config, tool registry & circuit breaker, RBAC-05 boundary |
