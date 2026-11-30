"""Unit 12: QA Review Workspace & Evaluation Provenance tests."""
import pytest
from fastapi.testclient import TestClient

from app.core.db import Base, SessionLocal, engine
from app.main import app
from app.modules.models import CaseRow
from app.modules.models_a import ConversationRow, MessageRow
from tests.auth_helpers import auth_headers

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


def _seed_case_with_conversation(case_id: str, conv_id: str, msg_id: str, tenant_id: str = "TNT-TEST",
                                 status: str = "CLOSED", severity: str = "HIGH", reopen_count: int = 0):
    db = SessionLocal()
    try:
        db.add(ConversationRow(conversation_id=conv_id, tenant_id=tenant_id, customer_id="cust-qa-1", status="RESOLVED_PENDING_CONFIRMATION"))
        db.add(MessageRow(message_id=msg_id, conversation_id=conv_id, sequence_no=1, direction="INBOUND",
                          author_type="CUSTOMER", author_id="cust-qa-1", content="Transaksi saya gagal tapi saldo terpotong"))
        db.add(CaseRow(case_id=case_id, tenant_id=tenant_id, customer_id="cust-qa-1", origin_conversation_id=conv_id,
                       customer_reference=f"REF-{case_id[-4:]}", category="TRANSACTION_DISPUTE",
                       severity_proposed=severity, severity_confirmed=severity, status=status, reopen_count=reopen_count))
        db.commit()
    finally:
        db.close()


def test_qa_workspace_access_is_restricted_to_human_qa_analyst():
    _seed_case_with_conversation("CAS-QA-AUTH", "CNV-QA-AUTH", "MSG-QA-AUTH-1")
    for role, actor in [("customer", "c1"), ("cs_agent", "a1"), ("supervisor", "s1"), ("admin", "adm1"), ("management", "m1")]:
        h = auth_headers(role, actor)
        assert client.get("/v1/qa/queue", headers=h).status_code == 403
        assert client.get("/v1/qa/items/CAS-QA-AUTH/evidence", headers=h).status_code == 403
        assert client.post("/v1/qa/reviews", json={"item_id": "CAS-QA-AUTH", "scores": {"identitas": 8}}, headers=h).status_code == 403


def test_qa_end_to_end_sampling_evidence_scoring_findings_and_metrics():
    _seed_case_with_conversation("CAS-QA-0001", "CNV-QA-0001", "MSG-QA-0001", severity="HIGH")
    qa = auth_headers("qa_analyst", "qa-u12-1")

    # 1. Queue lists eligible high-risk case
    q_res = client.get("/v1/qa/queue", headers=qa)
    assert q_res.status_code == 200
    assert any(it["case_id"] == "CAS-QA-0001" and it["mandatory_risk"] is True for it in q_res.json()["items"])

    # 2. Sampling draws mandatory high-risk case
    s_res = client.post("/v1/qa/sample", json={"seed": 7}, headers=qa)
    assert s_res.status_code == 200
    assert "CAS-QA-0001" in s_res.json()["selected_ids"]

    # 3. Evidence bundle returns source conversation & messages
    ev_res = client.get("/v1/qa/items/CAS-QA-0001/evidence", headers=qa)
    assert ev_res.status_code == 200
    ev = ev_res.json()
    assert ev["conversation"]["conversation_id"] == "CNV-QA-0001"
    assert ev["messages"][0]["message_id"] == "MSG-QA-0001"

    # 4. Citing a nonexistent/cross-conversation message fails validation (no fabricated evidence)
    bad_ev = client.post(
        "/v1/qa/reviews",
        json={
            "item_id": "CAS-QA-0001",
            "scores": {"identitas": 9, "sitasi": 8},
            "evidence_refs": {"message_ids": ["MSG-FAKE-999"]},
        },
        headers=qa,
    )
    assert bad_ev.status_code == 400
    assert bad_ev.json()["customer_message_id"] == "QA.EVIDENCE_INVALID"

    # 5. Empty scores without auto_fail rejected (no fabricated 0 score)
    empty_sc = client.post("/v1/qa/reviews", json={"item_id": "CAS-QA-0001", "scores": {}}, headers=qa)
    assert empty_sc.status_code == 400

    # 6. Valid review with verified message evidence persists provenance & COMPLETED status
    rev_res = client.post(
        "/v1/qa/reviews",
        json={
            "item_id": "CAS-QA-0001",
            "scores": {"identitas": 9, "sitasi": 8, "klasifikasi": 9, "tool": 8, "bukti": 9, "komunikasi": 8, "komitmen": 9, "penutupan": 8},
            "evidence_refs": {"message_ids": ["MSG-QA-0001"], "notes": "Identitas dan bukti terverifikasi"},
            "notes": "Penanganan baik",
        },
        headers=qa,
    )
    assert rev_res.status_code == 200, rev_res.text
    rev = rev_res.json()
    assert rev["status"] == "COMPLETED"
    assert rev["total"] == 68
    assert rev["conversation_id"] == "CNV-QA-0001"
    assert rev["evidence_refs"]["message_ids"] == ["MSG-QA-0001"]

    # 7. Create finding & progress status OPEN -> IN_PROGRESS -> RESOLVED
    f_res = client.post(
        "/v1/qa/findings",
        json={"review_id": rev["review_id"], "type": "knowledge_gap", "severity": "MEDIUM", "description": "Perlu artikel FAQ biaya kliring"},
        headers=qa,
    )
    assert f_res.status_code == 200, f_res.text
    fid = f_res.json()["finding_id"]
    assert f_res.json()["routed_to"] == "knowledge-manager"
    assert f_res.json()["status"] == "OPEN"

    upd = client.patch(
        f"/v1/qa/findings/{fid}",
        json={"status": "RESOLVED", "resolution_note": "Artikel ditambahkan"},
        headers=qa,
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "RESOLVED"

    # 8. QA summary returns real metrics & explicit denominator definitions
    sum_res = client.get("/v1/qa/summary", headers=qa)
    assert sum_res.status_code == 200
    s_body = sum_res.json()
    assert s_body["n"] == 1
    assert s_body["avg_total"] == 68
    assert s_body["eligible_cases"] == 1
    assert s_body["reviewed_cases"] == 1
    assert s_body["coverage_ratio"] == 1.0
    assert "source" in s_body["definitions"]
    assert "coverage_ratio" in s_body["definitions"]


def test_qa_auto_fail_and_tenant_isolation():
    _seed_case_with_conversation("CAS-QA-TEN-A", "CNV-QA-TEN-A", "MSG-TEN-A", tenant_id="TNT-TEST")
    _seed_case_with_conversation("CAS-QA-TEN-B", "CNV-QA-TEN-B", "MSG-TEN-B", tenant_id="TNT-OTHER")

    qa_a = auth_headers("qa_analyst", "qa-a", tenant="TNT-TEST")
    qa_b = auth_headers("qa_analyst", "qa-b", tenant="TNT-OTHER")

    # Cross-tenant evidence & review blocked (404)
    assert client.get("/v1/qa/items/CAS-QA-TEN-A/evidence", headers=qa_b).status_code == 404
    assert client.post("/v1/qa/reviews", json={"item_id": "CAS-QA-TEN-A", "auto_fail": "NO_CITATION"}, headers=qa_b).status_code == 404

    # Auto-fail forces score 0 and AUTO_FAILED status
    af = client.post(
        "/v1/qa/reviews",
        json={"item_id": "CAS-QA-TEN-B", "scores": {"identitas": 10}, "auto_fail": "NO_CITATION"},
        headers=qa_b,
    )
    assert af.status_code == 200, af.text
    assert af.json()["total"] == 0
    assert af.json()["status"] == "AUTO_FAILED"
    assert af.json()["auto_fail"] is True

    # Tenant A summary remains 0 (strict isolation)
    assert client.get("/v1/qa/summary", headers=qa_a).json()["n"] == 0
    assert client.get("/v1/qa/summary", headers=qa_b).json()["n"] == 1
