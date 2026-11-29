"""Unit 10: Approval Workflow UI & Durable Execution Boundary tests."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.db import Base, SessionLocal, engine
from app.main import app
from app.modules import corebank as Sim
from app.modules.models import ApprovalRow
from app.modules.models_a import ChannelSessionRow, ConversationRow
from tests.auth_helpers import auth_headers

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    Sim.PROFILE["value"] = "healthy"
    yield
    Sim.PROFILE["value"] = "healthy"


def _seed_conv(conv_id: str, tenant_id: str = "TNT-TEST", customer_id: str = "cust-u10", al: str = "AL2") -> None:
    db = SessionLocal()
    try:
        db.add(ConversationRow(conversation_id=conv_id, tenant_id=tenant_id, customer_id=customer_id, status="ACTIVE_HUMAN"))
        db.add(ChannelSessionRow(channel_session_id=f"SES-{conv_id}", conversation_id=conv_id, channel="WEB_CHAT", assurance_level=al))
        db.commit()
    finally:
        db.close()


def _create_approval(conv_id: str = "CNV-U10-1", tool_name: str = "card_limit_update", args: dict | None = None,
                     requester_role: str = "cs_agent", requester_id: str = "agent-req-1", tenant_id: str = "TNT-TEST"):
    payload = {
        "conversation_id": conv_id,
        "tool_name": tool_name,
        "args": args if args is not None else {"last4": "4821", "daily_limit": 25000000},
        "justification": "Permintaan kenaikan limit sementara setelah verifikasi nasabah",
        "risk_class": "WRITE_HIGH",
    }
    res = client.post("/v1/approvals", json=payload, headers=auth_headers(requester_role, requester_id, tenant=tenant_id))
    assert res.status_code == 200, res.text
    return res.json()


def test_self_approval_blocked_rbac02():
    _seed_conv("CNV-U10-SELF")
    created = _create_approval("CNV-U10-SELF", requester_role="supervisor", requester_id="sup-self-1")
    aid = created["approval_id"]

    res = client.post(
        f"/v1/approvals/{aid}/decide",
        json={"decision": "GRANTED", "comment": "mencoba menyetujui sendiri"},
        headers=auth_headers("supervisor", "sup-self-1"),
    )
    assert res.status_code in (401, 403), res.text
    assert res.json()["error_code"] == "E_UNAUTHORISED"


def test_unauthorized_roles_and_service_tokens_cannot_decide_or_execute():
    _seed_conv("CNV-U10-RBAC")
    created = _create_approval("CNV-U10-RBAC", requester_role="cs_agent", requester_id="agent-1")
    aid = created["approval_id"]

    for bad_role, bad_id in [("cs_agent", "agent-2"), ("customer", "cust-u10"), ("complaint_officer", "co-1"), ("qa_analyst", "qa-1"), ("admin", "adm-1")]:
        r_dec = client.post(
            f"/v1/approvals/{aid}/decide",
            json={"decision": "GRANTED", "comment": "unauthorized role"},
            headers=auth_headers(bad_role, bad_id),
        )
        assert r_dec.status_code == 403, f"{bad_role} should be forbidden: {r_dec.text}"

    # Service tokens cannot decide approvals
    svc_headers = auth_headers("supervisor", "test-worker", token_use="service", extra=["sla.read"])
    r_svc_dec = client.post(
        f"/v1/approvals/{aid}/decide",
        json={"decision": "GRANTED", "comment": "service token"},
        headers=svc_headers,
    )
    assert r_svc_dec.status_code in (401, 403), r_svc_dec.text

    # Grant with human supervisor, then verify unauthorized roles cannot execute
    r_grant = client.post(
        f"/v1/approvals/{aid}/decide",
        json={"decision": "GRANTED", "comment": "approved by supervisor"},
        headers=auth_headers("supervisor", "sup-1"),
    )
    assert r_grant.status_code == 200, r_grant.text

    r_agent_exec = client.post(
        f"/v1/approvals/{aid}/execute",
        json={"arguments": created["arguments_snapshot"]},
        headers=auth_headers("cs_agent", "agent-2"),
    )
    assert r_agent_exec.status_code == 403, r_agent_exec.text

    r_svc_exec = client.post(
        f"/v1/approvals/{aid}/execute",
        json={"arguments": created["arguments_snapshot"]},
        headers=svc_headers,
    )
    assert r_svc_exec.status_code in (401, 403), r_svc_exec.text


def test_prohibited_tool_rejected_on_approval_request():
    _seed_conv("CNV-U10-PROHIB")
    res = client.post(
        "/v1/approvals",
        json={
            "conversation_id": "CNV-U10-PROHIB",
            "tool_name": "execute_refund",
            "args": {"amount": 500000},
            "justification": "refund request",
            "risk_class": "WRITE_HIGH",
        },
        headers=auth_headers("cs_agent", "agent-1"),
    )
    assert res.status_code == 403, res.text
    assert res.json()["error_code"] == "E_PROHIBITED"


def test_granted_does_not_imply_execution_until_verified_execute():
    _seed_conv("CNV-U10-EXEC")
    args = {"last4": "4821", "daily_limit": 25000000}
    created = _create_approval("CNV-U10-EXEC", args=args)
    aid = created["approval_id"]
    assert created["effective_state"] == "PENDING"
    assert created["execution_status"] == "NOT_EXECUTED"

    # Decide GRANTED — execution must STILL remain NOT_EXECUTED
    granted = client.post(
        f"/v1/approvals/{aid}/decide",
        json={"decision": "GRANTED", "comment": "Dokumen lengkap dan limit terverifikasi"},
        headers=auth_headers("supervisor", "sup-2"),
    )
    assert granted.status_code == 200, granted.text
    g_body = granted.json()
    assert g_body["decision"] == "GRANTED"
    assert g_body["execution_status"] == "NOT_EXECUTED"
    assert g_body["effective_state"] == "GRANTED_AWAITING_EXECUTION"
    assert g_body["executed_at"] is None
    assert g_body["can_execute"] is True

    # Execute with verified exact arguments & hash
    executed = client.post(
        f"/v1/approvals/{aid}/execute",
        json={"arguments": args, "expected_arguments_hash": g_body["arguments_hash"]},
        headers=auth_headers("supervisor", "sup-2"),
    )
    assert executed.status_code == 200, executed.text
    e_body = executed.json()
    assert e_body["execution_status"] == "EXECUTED"
    assert e_body["effective_state"] == "EXECUTED"
    assert e_body["executed_by"] == "sup-2"
    assert e_body["executed_at"] is not None
    assert e_body["execution_result"]["daily_limit"] == 25000000
    assert e_body["execution_result"]["status"] == "UPDATED"
    assert e_body["can_execute"] is False

    # Replay execution must be blocked
    replay = client.post(
        f"/v1/approvals/{aid}/execute",
        json={"arguments": args},
        headers=auth_headers("supervisor", "sup-2"),
    )
    assert replay.status_code == 409, replay.text
    assert replay.json()["customer_message_id"] == "APPROVAL.ALREADY_EXECUTED"


def test_changed_arguments_fail_execution_and_tool_invoke():
    _seed_conv("CNV-U10-TAMPER")
    args = {"last4": "4821", "daily_limit": 25000000}
    created = _create_approval("CNV-U10-TAMPER", args=args)
    aid = created["approval_id"]

    client.post(
        f"/v1/approvals/{aid}/decide",
        json={"decision": "GRANTED", "comment": "ok 25jt"},
        headers=auth_headers("supervisor", "sup-2"),
    )

    tampered = {"last4": "4821", "daily_limit": 99000000}
    r_tamper = client.post(
        f"/v1/approvals/{aid}/execute",
        json={"arguments": tampered},
        headers=auth_headers("supervisor", "sup-2"),
    )
    assert r_tamper.status_code == 409, r_tamper.text
    assert r_tamper.json()["error_code"] == "E_APPROVAL_ARGS_MISMATCH"

    # Ensure execution status stayed NOT_EXECUTED
    detail = client.get(f"/v1/approvals/{aid}", headers=auth_headers("supervisor", "sup-2")).json()
    assert detail["execution_status"] == "NOT_EXECUTED"

    # Also test /v1/tools/invoke boundary for WRITE_HIGH approval-gated tool
    r_no_app = client.post(
        "/v1/tools/invoke",
        json={"conversation_id": "CNV-U10-TAMPER", "tool_name": "card_limit_update", "arguments": args},
        headers=auth_headers("supervisor", "sup-2"),
    )
    assert r_no_app.status_code == 200
    assert r_no_app.json()["decision"]["decision"] == "ALLOW_WITH_APPROVAL"
    assert r_no_app.json()["executed"] is False
    assert r_no_app.json()["approval_required"] is True

    r_invoke_tamper = client.post(
        "/v1/tools/invoke",
        json={"conversation_id": "CNV-U10-TAMPER", "tool_name": "card_limit_update", "arguments": tampered, "approval_id": aid},
        headers=auth_headers("supervisor", "sup-2"),
    )
    assert r_invoke_tamper.status_code == 409
    assert r_invoke_tamper.json()["error_code"] == "E_APPROVAL_ARGS_MISMATCH"

    r_invoke_ok = client.post(
        "/v1/tools/invoke",
        json={"conversation_id": "CNV-U10-TAMPER", "tool_name": "card_limit_update", "arguments": args, "approval_id": aid},
        headers=auth_headers("supervisor", "sup-2"),
    )
    assert r_invoke_ok.status_code == 200, r_invoke_ok.text
    assert r_invoke_ok.json()["executed"] is True
    assert r_invoke_ok.json()["result"]["daily_limit"] == 25000000

    detail_after = client.get(f"/v1/approvals/{aid}", headers=auth_headers("supervisor", "sup-2")).json()
    assert detail_after["execution_status"] == "EXECUTED"


def test_expired_approval_blocks_decision_and_execution():
    _seed_conv("CNV-U10-EXP")
    c1 = _create_approval("CNV-U10-EXP")
    c2 = _create_approval("CNV-U10-EXP")

    # Approve c2 before expiring it
    r_g = client.post(
        f"/v1/approvals/{c2['approval_id']}/decide",
        json={"decision": "GRANTED", "comment": "grant before expiry"},
        headers=auth_headers("supervisor", "sup-2"),
    )
    assert r_g.status_code == 200

    # Backdate both approvals in DB
    db = SessionLocal()
    try:
        past = datetime.now(timezone.utc) - timedelta(minutes=5)
        for aid in (c1["approval_id"], c2["approval_id"]):
            row = db.query(ApprovalRow).filter_by(approval_id=aid).one()
            row.expires_at = past
        db.commit()
    finally:
        db.close()

    r_dec_exp = client.post(
        f"/v1/approvals/{c1['approval_id']}/decide",
        json={"decision": "GRANTED", "comment": "late"},
        headers=auth_headers("supervisor", "sup-2"),
    )
    assert r_dec_exp.status_code == 409
    assert r_dec_exp.json()["customer_message_id"] == "APPROVAL.EXPIRED"

    r_exec_exp = client.post(
        f"/v1/approvals/{c2['approval_id']}/execute",
        json={"arguments": c2["arguments_snapshot"]},
        headers=auth_headers("supervisor", "sup-2"),
    )
    assert r_exec_exp.status_code == 422
    assert r_exec_exp.json()["customer_message_id"] == "APPROVAL.EXPIRED"

    detail_c2 = client.get(f"/v1/approvals/{c2['approval_id']}", headers=auth_headers("supervisor", "sup-2")).json()
    assert detail_c2["effective_state"] == "GRANTED_EXPIRED"
    assert detail_c2["can_execute"] is False


def test_failed_tool_execution_persists_failed_state_without_claiming_success():
    _seed_conv("CNV-U10-FAIL")
    args = {"last4": "4821", "daily_limit": 20000000}
    created = _create_approval("CNV-U10-FAIL", args=args)
    aid = created["approval_id"]

    client.post(
        f"/v1/approvals/{aid}/decide",
        json={"decision": "GRANTED", "comment": "approve prior to upstream failure"},
        headers=auth_headers("supervisor", "sup-2"),
    )

    Sim.PROFILE["value"] = "error_500"
    res = client.post(
        f"/v1/approvals/{aid}/execute",
        json={"arguments": args},
        headers=auth_headers("supervisor", "sup-2"),
    )
    assert res.status_code == 502, res.text
    assert res.json()["error_code"] == "E_UPSTREAM"

    detail = client.get(f"/v1/approvals/{aid}", headers=auth_headers("supervisor", "sup-2")).json()
    assert detail["execution_status"] == "FAILED"
    assert detail["effective_state"] == "EXECUTION_FAILED"
    assert detail["execution_result"] is None
    assert detail["execution_error"]
    assert any(ev["action"] == "approval.execution_failed" for ev in detail.get("audit_events", []))


def test_approval_audit_trail_and_tenant_isolation():
    _seed_conv("CNV-U10-TEN-A", tenant_id="TNT-TEST")
    _seed_conv("CNV-U10-TEN-B", tenant_id="TNT-OTHER")

    a_test = _create_approval("CNV-U10-TEN-A", tenant_id="TNT-TEST")
    b_other = _create_approval("CNV-U10-TEN-B", tenant_id="TNT-OTHER")

    # Cross-tenant isolation: TNT-OTHER supervisor cannot read, decide, or execute TNT-TEST approval
    other_sup = auth_headers("supervisor", "sup-other", tenant="TNT-OTHER")
    assert client.get(f"/v1/approvals/{a_test['approval_id']}", headers=other_sup).status_code == 404
    assert client.post(
        f"/v1/approvals/{a_test['approval_id']}/decide",
        json={"decision": "GRANTED", "comment": "cross-tenant"},
        headers=other_sup,
    ).status_code == 404
    assert client.post(
        f"/v1/approvals/{a_test['approval_id']}/execute",
        json={"arguments": a_test["arguments_snapshot"]},
        headers=other_sup,
    ).status_code == 404

    # Non-default tenant TNT-OTHER workflow records audit events under TNT-OTHER
    r_dec_b = client.post(
        f"/v1/approvals/{b_other['approval_id']}/decide",
        json={"decision": "GRANTED", "comment": "disetujui tenant other"},
        headers=other_sup,
    )
    assert r_dec_b.status_code == 200
    r_exec_b = client.post(
        f"/v1/approvals/{b_other['approval_id']}/execute",
        json={"arguments": b_other["arguments_snapshot"]},
        headers=other_sup,
    )
    assert r_exec_b.status_code == 200

    audit_res = client.get(f"/v1/approvals/{b_other['approval_id']}/audit", headers=other_sup)
    assert audit_res.status_code == 200
    actions = [ev["action"] for ev in audit_res.json()["events"]]
    assert actions == ["approval.requested", "approval.granted", "approval.executed"]
    assert all(ev["tenant_id"] == "TNT-OTHER" for ev in audit_res.json()["events"])
