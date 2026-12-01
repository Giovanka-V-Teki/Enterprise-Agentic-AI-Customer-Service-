"""Unit 17 — End-to-End Cross-Role Journey, Security Matrix & Operational Release Verification."""
from __future__ import annotations

import os
import time
import uuid

from fastapi.testclient import TestClient
from jose import jwt

from app.main import app

client = TestClient(app)


def _token(role: str, actor_id: str, tenant_id: str) -> dict[str, str]:
    key = os.environ["JWT_SIGNING_KEY"]
    iss = os.environ["JWT_ISSUER"]
    aud = os.environ["JWT_AUDIENCE"]
    now = int(time.time())
    tok = jwt.encode(
        {
            "sub": actor_id,
            "iss": iss,
            "aud": aud,
            "iat": now,
            "exp": now + 900,
            "jti": uuid.uuid4().hex,
            "tenant_id": tenant_id,
            "role": role,
            "token_use": "access",
            "assurance_level": "AL0",
        },
        key,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {tok}"}


def test_e2e_all_eight_human_roles_and_operational_smoke():
    tid = f"TNT-U17-{uuid.uuid4().hex[:6]}"

    # 0. Operational smoke checks
    assert client.get("/healthz").status_code == 200
    r_ready = client.get("/readyz")
    assert r_ready.status_code == 200
    assert r_ready.json()["status"] == "ready"

    # 1. Customer: create complaint & track own complaints
    cust_hdr = _token("customer", "CUST-U17-1", tid)
    r_cmp = client.post(
        "/v1/customer/complaints",
        headers=cust_hdr,
        json={
            "category": "TRANSACTION_DISPUTE",
            "priority": "HIGH",
            "description": "Transaksi kartu kredit terpotong ganda saat pembayaran merchant.",
        },
    )
    assert r_cmp.status_code in (200, 201)
    r_track = client.get("/v1/customer/complaints", headers=cust_hdr)
    assert r_track.status_code == 200
    track_data = r_track.json()
    items = track_data if isinstance(track_data, list) else track_data.get("items", [])
    assert len(items) >= 1

    # 2. CS Agent: view workspace queue
    agent_hdr = _token("cs_agent", "AGENT-U17-1", tid)
    assert client.get("/v1/workspace/queue", headers=agent_hdr).status_code == 200

    # 3. Complaint Officer: view complaints/cases & SLA records
    officer_hdr = _token("complaint_officer", "OFFICER-U17-1", tid)
    assert client.get("/v1/workspace/sla/records", headers=officer_hdr).status_code == 200

    # 4. Supervisor: run workers, inspect approvals, verify audit hash-chain
    sup_hdr = _token("supervisor", "SUP-U17-1", tid)
    r_wrk = client.post("/internal/workers/run", headers=sup_hdr)
    assert r_wrk.status_code == 200
    assert r_wrk.json()["sla_tick"]["status"] == "OK"
    assert client.get("/v1/approvals", headers=sup_hdr).status_code == 200
    r_aud = client.get("/v1/audit/verify", headers=sup_hdr)
    assert r_aud.status_code == 200
    assert r_aud.json()["valid"] is True

    # 5. Knowledge Manager: list articles & test retrieval
    km_hdr = _token("knowledge_manager", "KM-U17-1", tid)
    assert client.get("/v1/knowledge/articles", headers=km_hdr).status_code == 200
    assert client.get("/v1/knowledge/search?q=biaya&audience=customer", headers=km_hdr).status_code == 200

    # 6. QA Analyst: summary & queue
    qa_hdr = _token("qa_analyst", "QA-U17-1", tid)
    assert client.get("/v1/qa/summary", headers=qa_hdr).status_code == 200
    assert client.get("/v1/qa/queue", headers=qa_hdr).status_code == 200

    # 7. Management: executive overview & filter-matched CSV export
    mgmt_hdr = _token("management", "MGMT-U17-1", tid)
    r_ov = client.get("/v1/analytics/overview?days=30", headers=mgmt_hdr)
    assert r_ov.status_code == 200
    assert r_ov.json()["operational"]["tickets_total"] >= 1
    assert client.get("/v1/analytics/export.csv?kind=summary&days=30", headers=mgmt_hdr).status_code == 200

    # 8. Admin: secret-safe overview, tools, roles, config
    admin_hdr = _token("admin", "ADMIN-U17-1", tid)
    assert client.get("/v1/admin/overview", headers=admin_hdr).status_code == 200
    assert client.get("/v1/admin/tools", headers=admin_hdr).status_code == 200
    assert client.get("/v1/admin/roles", headers=admin_hdr).status_code == 200
    assert client.get("/v1/admin/config", headers=admin_hdr).status_code == 200


def test_release_security_matrix_unauthenticated_and_cross_role_denials():
    tid = f"TNT-U17-SEC-{uuid.uuid4().hex[:6]}"

    # Unauthenticated requests must return 401
    for path in (
        "/v1/customer/complaints",
        "/v1/workspace/queue",
        "/v1/qa/summary",
        "/v1/analytics/overview",
        "/v1/admin/overview",
        "/v1/audit/verify",
    ):
        assert client.get(path).status_code == 401, f"expected 401 on {path}"

    # Customer denied on all internal workspaces
    cust_hdr = _token("customer", "CUST-DENY", tid)
    for path in ("/v1/workspace/queue", "/v1/qa/summary", "/v1/analytics/overview", "/v1/admin/overview", "/v1/audit/verify"):
        assert client.get(path, headers=cust_hdr).status_code == 403

    # RBAC-05: Admin denied conversation content, QA, analytics, and audit trails
    admin_hdr = _token("admin", "ADMIN-DENY", tid)
    for path in ("/v1/workspace/conversations/CNV-1", "/v1/qa/summary", "/v1/analytics/overview", "/v1/audit/recent"):
        assert client.get(path, headers=admin_hdr).status_code == 403

    # Management denied operational/admin mutations
    mgmt_hdr = _token("management", "MGMT-DENY", tid)
    for path in ("/v1/admin/overview", "/v1/qa/summary", "/v1/audit/recent"):
        assert client.get(path, headers=mgmt_hdr).status_code == 403
