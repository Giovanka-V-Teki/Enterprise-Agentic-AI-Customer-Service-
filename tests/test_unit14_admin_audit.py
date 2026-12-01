"""Unit 14 — Administration & Audit Workspace security, RBAC-05, and workflow tests."""
from __future__ import annotations

import os
import time
import uuid

from fastapi.testclient import TestClient
from jose import jwt

from app.main import app

client = TestClient(app)


def _token(role: str, actor_id: str, tenant_id: str = "TNT-U14") -> dict[str, str]:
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


def test_admin_endpoints_authorization_and_rbac05():
    tid = f"TNT-U14-{uuid.uuid4().hex[:6]}"
    admin_hdr = _token("admin", "ADMIN-1", tid)

    # Admin can access all /v1/admin/* endpoints
    for path in ("/v1/admin/overview", "/v1/admin/tools", "/v1/admin/roles", "/v1/admin/config"):
        r = client.get(path, headers=admin_hdr)
        assert r.status_code == 200, f"admin expected 200 on {path}, got {r.status_code}"

    # Non-admin roles are denied on /v1/admin/*
    for role in ("customer", "cs_agent", "supervisor", "management", "qa_analyst"):
        hdr = _token(role, f"U-{role}", tid)
        for path in ("/v1/admin/overview", "/v1/admin/tools", "/v1/admin/roles", "/v1/admin/config"):
            r = client.get(path, headers=hdr)
            assert r.status_code == 403, f"{role} expected 403 on {path}, got {r.status_code}"

    # RBAC-05: admin cannot read conversations or supervisor audit trails
    r_conv = client.get("/v1/workspace/conversations/CNV-ANY", headers=admin_hdr)
    assert r_conv.status_code == 403
    r_audit = client.get("/v1/audit/recent", headers=admin_hdr)
    assert r_audit.status_code == 403


def test_admin_overview_and_config_never_leak_secrets():
    tid = f"TNT-U14-SEC-{uuid.uuid4().hex[:6]}"
    admin_hdr = _token("admin", "ADMIN-SEC", tid)
    jwt_secret = os.environ.get("JWT_SIGNING_KEY", "")
    llm_secret = os.environ.get("LLM_API_KEY", "")

    for path in ("/v1/admin/overview", "/v1/admin/config"):
        r = client.get(path, headers=admin_hdr)
        assert r.status_code == 200
        raw = r.text
        if jwt_secret:
            assert jwt_secret not in raw
        if llm_secret and len(llm_secret) > 6:
            assert llm_secret not in raw
        assert "password" not in raw.lower()


def test_admin_tool_registry_and_config_mutations_audited_and_verified_by_supervisor():
    tid = f"TNT-U14-MUT-{uuid.uuid4().hex[:6]}"
    admin_hdr = _token("admin", "ADMIN-MUT", tid)
    sup_hdr = _token("supervisor", "SUP-AUD", tid)

    # Prohibited tool cannot be edited
    r_prohib = client.patch(
        "/v1/admin/tools/transfer_funds",
        headers=admin_hdr,
        json={"circuit_open": False},
    )
    assert r_prohib.status_code == 403

    # WRITE_HIGH tool cannot disable approval
    r_inv = client.patch(
        "/v1/admin/tools/card_limit_update",
        headers=admin_hdr,
        json={"approval": False},
    )
    assert r_inv.status_code == 400

    # Open circuit breaker on knowledge_search, then close it back
    r_open = client.patch(
        "/v1/admin/tools/knowledge_search",
        headers=admin_hdr,
        json={"circuit_open": True, "timeout_ms": 4000, "reason": "test_maintenance"},
    )
    assert r_open.status_code == 200
    assert r_open.json()["circuit_open"] is True
    assert r_open.json()["timeout_ms"] == 4000

    r_close = client.patch(
        "/v1/admin/tools/knowledge_search",
        headers=admin_hdr,
        json={"circuit_open": False, "timeout_ms": 3000, "reason": "restore_after_test"},
    )
    assert r_close.status_code == 200
    assert r_close.json()["circuit_open"] is False

    # Config update validation & success
    r_bad_cfg = client.patch(
        "/v1/admin/config",
        headers=admin_hdr,
        json={"default_sla_warning_pct": 10},
    )
    assert r_bad_cfg.status_code == 400

    r_ok_cfg = client.patch(
        "/v1/admin/config",
        headers=admin_hdr,
        json={"default_sla_warning_pct": 85, "maintenance_banner": "Uji pemeliharaan"},
    )
    assert r_ok_cfg.status_code == 200
    assert r_ok_cfg.json()["runtime"]["default_sla_warning_pct"] == 85

    # Restore default runtime config
    client.patch(
        "/v1/admin/config",
        headers=admin_hdr,
        json={"default_sla_warning_pct": 80, "maintenance_banner": ""},
    )

    # Supervisor can inspect recent audit events and verify hash-chain integrity
    r_recent = client.get("/v1/audit/recent?limit=20", headers=sup_hdr)
    assert r_recent.status_code == 200
    actions = {item["action"] for item in r_recent.json()["items"]}
    assert "admin.tool.updated" in actions
    assert "admin.config.updated" in actions

    r_verify = client.get("/v1/audit/verify", headers=sup_hdr)
    assert r_verify.status_code == 200
    assert r_verify.json()["valid"] is True
