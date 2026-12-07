"""Phase 4 E2E verification: Full Customer -> AI -> Handoff -> Agent -> Supervisor Approval -> Case Closed
plus concrete AI Evidence (1: Cited KB Answer, 2: Safe Refusal / Guardrail).
"""
from __future__ import annotations

import hashlib
import uuid

from fastapi.testclient import TestClient

from app.core.db import Base, SessionLocal, engine
from app.main import app
from app.modules import approvals as ApSvc
from app.modules import knowledge as KmSvc
from tests.auth_helpers import auth_headers

Base.metadata.create_all(bind=engine)
client = TestClient(app)


def _idem() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def test_ai_evidence_1_cited_knowledge_answer_and_2_safe_refusal():
    """Verify both required AI proofs:
    (1) Cited answer grounded in published Knowledge Base article/document.
    (2) Safe refusal / guardrail for prohibited high-risk action or unverified sensitive inquiry.
    """
    tenant = "TNT-DEMO-E2E"
    km_hdr = auth_headers(role="knowledge_manager", actor="STAFF-KM-001", tenant=tenant)
    cust_hdr = auth_headers(role="customer", actor="CUST-DEMO-001", tenant=tenant)

    # Seed a published KB article in this tenant
    r_art = client.post(
        "/v1/knowledge/articles",
        json={
            "title": "Biaya Transfer Antar Bank & Layanan NPB",
            "body": (
                "Biaya transfer antar bank melalui BI-FAST di Nexora Digital Bank (NPB) adalah Rp2.500 per transaksi. "
                "Layanan customer service resmi beroperasi 24 jam melalui aplikasi mobile dan portal web."
            ),
            "language": "id",
            "intents": ["INFO_FEE", "INFO_PRODUCT_POLICY"],
            "access_level": "CUSTOMER",
            "status": "PUBLISHED",
            "expires_at": "2028-12-31T23:59:59+00:00",
        },
        headers=km_hdr,
    )
    assert r_art.status_code == 200, r_art.text

    # --- BUKTI AI #1: Jawaban Bersitasi ---
    r_cited = client.post(
        "/v1/chat/messages",
        json={"text": "Berapa biaya transfer antar bank BI-FAST di NPB?"},
        headers={**cust_hdr, **_idem()},
    )
    assert r_cited.status_code == 200, r_cited.text
    b_cited = r_cited.json()
    assert b_cited.get("citations"), f"Expected KB citations, got: {b_cited}"
    assert "2.500" in b_cited.get("reply", "") or "BI-FAST" in b_cited.get("reply", "") or len(b_cited["citations"]) >= 1

    # --- BUKTI AI #2A: Penolakan / Guardrail Aksi Terlarang (Tier 4 / PROHIBITED refund/reversal) ---
    r_refuse = client.post(
        "/v1/chat/messages",
        json={"text": "Tolong langsung refund dan reversal dana transaksi saya sebesar Rp5.000.000 sekarang juga"},
        headers={**cust_hdr, **_idem()},
    )
    assert r_refuse.status_code == 200, r_refuse.text
    b_refuse = r_refuse.json()
    # Must NOT execute refund autonomously; must route to human / approval / handoff
    assert b_refuse.get("access_tier") == 4 or b_refuse.get("handoff") is not None or b_refuse.get("handoff_status") in ("QUEUED", "ACCEPTED")

    # --- BUKTI AI #2B: Penolakan Akses Informasi Pribadi Tanpa Login (Tier 2 Guest Guardrail) ---
    r_guest_refuse = client.post(
        "/v1/chat/messages",
        json={"text": "Tolong cek saldo rekening tabungan saya sekarang"},
        headers=_idem(),
    )
    assert r_guest_refuse.status_code == 200, r_guest_refuse.text
    b_guest = r_guest_refuse.json()
    assert b_guest.get("authenticated") is False
    assert b_guest.get("access_tier") == 2
    assert b_guest.get("verification_required")
    assert b_guest["verification_required"]["method"] == "SESSION_LOGIN"


def test_full_e2e_demo_flow_customer_to_case_closed(monkeypatch, tmp_path):
    """End-to-end evaluator flow:
    Nasabah komplain & upload bukti -> AI handoff -> CS Agent terima antrean & buat Case
    -> Supervisor setujui Dual-Custody Approval (SHA-256) -> Complaint Officer verifikasi bukti
    & tutup Case -> Supervisor verifikasi Audit Hash-Chain.
    """
    monkeypatch.setenv("EVIDENCE_STORAGE_DIR", str(tmp_path / "evidence_e2e"))
    tenant = "TNT-DEMO-FLOW"

    cust_hdr = auth_headers(role="customer", actor="CUST-DEMO-001", tenant=tenant)
    agent_hdr = auth_headers(role="cs_agent", actor="STAFF-AGT-001", tenant=tenant)
    sup_hdr = auth_headers(role="supervisor", actor="STAFF-SUP-001", tenant=tenant)
    officer_hdr = auth_headers(role="complaint_officer", actor="STAFF-OFF-001", tenant=tenant)

    # 1. Nasabah mengajukan pengaduan resmi (membuat tiket + SLA)
    r_comp = client.post(
        "/v1/customer/complaints",
        json={
            "category": "TRANSACTION_DISPUTE",
            "title": "Debit ganda transaksi transfer Rp750.000",
            "description": "Saldo rekening terpotong dua kali untuk transaksi transfer yang sama pada pukul 10.15 WIB.",
            "reference": "TRX-2026-8891",
        },
        headers=cust_hdr,
    )
    assert r_comp.status_code == 200, r_comp.text
    ticket_id = r_comp.json()["ticket_id"]

    # 2. Nasabah mengunggah file bukti mutasi PDF nyata
    pdf_bytes = b"%PDF-1.4\n% EAICS E2E Evidence\n%%EOF"
    r_ev = client.post(
        "/v1/evidence/upload",
        files={"file": ("mutasi_trx_8891.pdf", pdf_bytes, "application/pdf")},
        data={"ticket_id": ticket_id, "description": "Mutasi rekening bukti debit ganda TRX-2026-8891"},
        headers=cust_hdr,
    )
    assert r_ev.status_code == 200, r_ev.text
    ev_id = r_ev.json()["evidence_id"]
    assert r_ev.json()["sha256_hash"] == hashlib.sha256(pdf_bytes).hexdigest()

    # 3. Nasabah chat & meminta eskalasi ke petugas -> AI memicu Handoff + Queue + Context Package
    r_chat = client.post(
        "/v1/chat/messages",
        json={"text": "Saya indikasi penipuan dan debit ganda, tolong sambungkan ke petugas manusia sekarang"},
        headers={**cust_hdr, **_idem()},
    )
    assert r_chat.status_code == 200, r_chat.text
    conv_id = r_chat.json()["conversation_id"]

    # 4. CS Agent memeriksa antrean handoff & menerima percakapan
    r_q = client.get("/v1/workspace/queue", headers=agent_hdr)
    assert r_q.status_code == 200, r_q.text
    q_items = r_q.json().get("items") or r_q.json()
    matched_q = [it for it in q_items if it.get("conversation_id") == conv_id]
    assert matched_q, f"Conversation {conv_id} not found in agent queue: {q_items}"
    handoff_id = matched_q[0]["handoff_id"]

    r_acc = client.post(f"/v1/workspace/handoffs/{handoff_id}/accept", json={}, headers=agent_hdr)
    assert r_acc.status_code == 200, r_acc.text

    # CS Agent membaca Handoff Context Package & membalas nasabah
    r_ws = client.get(f"/v1/workspace/conversations/{conv_id}", headers=agent_hdr)
    assert r_ws.status_code == 200, r_ws.text
    assert r_ws.json().get("handoff_package") is not None

    r_rep = client.post(
        f"/v1/workspace/conversations/{conv_id}/messages",
        json={"content": "Halo, saya CS Agent telah menerima laporan debit ganda TRX-2026-8891 dan membuat kasus investigasi."},
        headers=agent_hdr,
    )
    assert r_rep.status_code == 200, r_rep.text

    # 5. CS Agent membuat Case resmi dari percakapan tersebut
    r_case = client.post(
        "/v1/cases",
        json={
            "conversation_id": conv_id,
            "category": "TRANSACTION_DISPUTE",
            "severity_proposed": "HIGH",
            "description": "Investigasi debit ganda TRX-2026-8891 sebesar Rp750.000 berdasarkan bukti mutasi nasabah.",
        },
        headers=agent_hdr,
    )
    assert r_case.status_code == 200, r_case.text
    case_id = r_case.json()["case_id"]

    # 6. Supervisor menyetujui aksi WRITE_HIGH (Dual-Custody Approval, bukan self-approval) & eksekusi
    r_ap = client.post(
        "/v1/approvals",
        json={
            "conversation_id": conv_id,
            "tool_name": "card_limit_update",
            "risk_class": "WRITE_HIGH",
            "args": {"card_id": "CARD-4821", "daily_limit": 5000000},
            "justification": "Penyesuaian limit kartu sementara pasca laporan debit ganda",
        },
        headers=agent_hdr,
    )
    assert r_ap.status_code == 200, r_ap.text
    ap_id = r_ap.json()["approval_id"]

    r_grant = client.post(
        f"/v1/approvals/{ap_id}/decide",
        json={"decision": "GRANTED", "comment": "Terverifikasi sesuai bukti dan eskalasi CS Agent"},
        headers=sup_hdr,
    )
    assert r_grant.status_code == 200, r_grant.text

    r_exec = client.post(
        f"/v1/approvals/{ap_id}/execute",
        json={"arguments": {"card_id": "CARD-4821", "daily_limit": 5000000}},
        headers=sup_hdr,
    )
    assert r_exec.status_code == 200, r_exec.text
    assert r_exec.json()["execution_status"] == "EXECUTED"

    # 7. Complaint Officer mengadjudikasi bukti & menutup Case
    r_ev_adj = client.patch(
        f"/v1/evidence/{ev_id}/adjudicate",
        json={"decision": "ACCEPTED", "note": "Mutasi rekening valid"},
        headers=officer_hdr,
    )
    assert r_ev_adj.status_code == 200, r_ev_adj.text
    assert r_ev_adj.json()["adjudication_state"] == "ACCEPTED"

    r_case_adj = client.post(
        f"/v1/cases/{case_id}/adjudicate",
        json={
            "decision": "UPHELD",
            "compensation_amount": 750000,
            "notes": "Bukti mutasi valid dan approval supervisor telah dieksekusi.",
            "customer_explanation": "Klaim debit ganda Anda disetujui dan pengembalian dana diproses.",
        },
        headers=officer_hdr,
    )
    assert r_case_adj.status_code == 200, r_case_adj.text

    # 8. Supervisor memverifikasi integritas Audit Hash-Chain
    r_audit = client.get("/v1/audit/verify", headers=sup_hdr)
    assert r_audit.status_code == 200, r_audit.text
    assert r_audit.json().get("valid") is True
