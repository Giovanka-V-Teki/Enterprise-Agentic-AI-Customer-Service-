"""Phase 2 tests: Durable DB OTP, Durable DB Consent, and Real Multipart Evidence Upload/Download/Adjudicate."""
from __future__ import annotations

import hashlib
import uuid

from fastapi.testclient import TestClient

from app.core.db import Base, SessionLocal, engine
from app.main import app
from app.modules import auth as AuthSvc
from app.modules import evidence as EvSvc
from app.modules.models import EvidenceFileRow
from app.modules.models_a import ConsentRow, OtpChallengeRow
from tests.auth_helpers import auth_headers

Base.metadata.create_all(bind=engine)
client = TestClient(app)


def test_durable_otp_persists_in_db_and_survives_memory_clear():
    cust_hdr = auth_headers(role="customer", actor="cust-phase2-otp", tenant="TNT-P2")
    # Create a customer conversation first
    r_chat = client.post(
        "/v1/chat/messages",
        json={"text": "Halo, saya ingin cek rekening"},
        headers={**cust_hdr, "Idempotency-Key": uuid.uuid4().hex},
    )
    assert r_chat.status_code == 200, r_chat.text
    conv_id = r_chat.json()["conversation_id"]

    # Request step-up OTP challenge
    r_ch = client.post(
        "/v1/customer/chat/step-up/challenge",
        json={"conversation_id": conv_id, "purpose": "SENSITIVE_REQUEST"},
        headers=cust_hdr,
    )
    assert r_ch.status_code == 200, r_ch.text
    body = r_ch.json()
    cid = body["challenge_id"]
    assert body["durable"] is True

    # Confirm DB row exists with SHA-256 hash and NO plaintext code
    db = SessionLocal()
    try:
        row = db.query(OtpChallengeRow).filter_by(challenge_id=cid).first()
        assert row is not None
        assert row.status == "PENDING"
        assert row.code_hash == hashlib.sha256(b"123456").hexdigest()
        assert "123456" not in row.code_hash
    finally:
        db.close()

    # Clear all in-memory OTP state to prove 100% DB durability
    AuthSvc._challenges.clear()
    AuthSvc._attempts.clear()

    # Verify OTP using DB-backed challenge
    r_ver = client.post(
        "/v1/customer/chat/step-up/verify",
        json={"conversation_id": conv_id, "challenge_id": cid, "code": "123456"},
        headers=cust_hdr,
    )
    assert r_ver.status_code == 200, r_ver.text
    vbody = r_ver.json()
    assert vbody["verified"] is True
    assert vbody["assurance_level"] == "AL2"
    assert vbody["durable"] is True

    # Confirm DB row marked VERIFIED and cannot be replayed
    db = SessionLocal()
    try:
        row = db.query(OtpChallengeRow).filter_by(challenge_id=cid).first()
        assert row.status == "VERIFIED"
        assert row.used_at is not None
    finally:
        db.close()

    r_replay = client.post(
        "/v1/customer/chat/step-up/verify",
        json={"conversation_id": conv_id, "challenge_id": cid, "code": "123456"},
        headers=cust_hdr,
    )
    assert r_replay.status_code == 404


def test_durable_consent_persists_and_readable_via_api():
    cust_hdr = auth_headers(role="customer", actor="cust-phase2-consent", tenant="TNT-P2")
    r_chat = client.post(
        "/v1/chat/messages",
        json={"text": "Halo"},
        headers={**cust_hdr, "Idempotency-Key": uuid.uuid4().hex},
    )
    assert r_chat.status_code == 200
    conv_id = r_chat.json()["conversation_id"]

    r_c = client.post(
        "/v1/customer/chat/consent",
        json={"conversation_id": conv_id, "purpose": "SENSITIVE_REQUEST", "granted": True, "text_version": "v2"},
        headers=cust_hdr,
    )
    assert r_c.status_code == 200, r_c.text

    # Clear in-memory consent list and verify DB read still works
    AuthSvc._consents.clear()
    db = SessionLocal()
    try:
        assert AuthSvc.has_consent(db, conv_id, "SENSITIVE_REQUEST") is True
        row = db.query(ConsentRow).filter_by(conversation_id=conv_id, purpose="SENSITIVE_REQUEST").first()
        assert row is not None and row.granted is True
    finally:
        db.close()

    r_list = client.get(f"/v1/customer/chat/consents?conversation_id={conv_id}", headers=cust_hdr)
    assert r_list.status_code == 200
    assert len(r_list.json()["items"]) >= 1
    assert r_list.json()["items"][0]["purpose"] == "SENSITIVE_REQUEST"


def test_real_multipart_evidence_upload_download_isolation_and_adjudication(monkeypatch, tmp_path):
    monkeypatch.setenv("EVIDENCE_STORAGE_DIR", str(tmp_path / "evidence"))

    cust_a = auth_headers(role="customer", actor="cust-ev-a", tenant="TNT-P2")
    cust_b = auth_headers(role="customer", actor="cust-ev-b", tenant="TNT-P2")
    officer = auth_headers(role="complaint_officer", actor="officer-p2", tenant="TNT-P2")
    admin_hdr = auth_headers(role="admin", actor="admin-p2", tenant="TNT-P2")

    # 1. Customer A submits complaint
    r_comp = client.post(
        "/v1/customer/complaints",
        json={
            "category": "TRANSACTION_DISPUTE",
            "title": "Debit ganda transaksi ATM",
            "description": "Saldo terpotong dua kali untuk transaksi yang sama.",
        },
        headers=cust_a,
    )
    assert r_comp.status_code == 200, r_comp.text
    ticket_id = r_comp.json()["ticket_id"]

    # 2. Reject unsupported file type
    r_bad = client.post(
        "/v1/evidence/upload",
        files={"file": ("malware.exe", b"MZ-fake-binary", "application/octet-stream")},
        data={"ticket_id": ticket_id, "description": "File tidak valid"},
        headers=cust_a,
    )
    assert r_bad.status_code in (400, 422)

    # 3. Upload valid PDF evidence
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF"
    expected_sha = hashlib.sha256(pdf_bytes).hexdigest()
    r_up = client.post(
        "/v1/evidence/upload",
        files={"file": ("bukti_mutasi.pdf", pdf_bytes, "application/pdf")},
        data={"ticket_id": ticket_id, "description": "Mutasi rekening bukti debit ganda"},
        headers=cust_a,
    )
    assert r_up.status_code == 200, r_up.text
    ev = r_up.json()
    ev_id = ev["evidence_id"]
    assert ev["sha256_hash"] == expected_sha
    assert ev["original_filename"] == "bukti_mutasi.pdf"
    assert ev["file_size_bytes"] == len(pdf_bytes)
    assert ev["adjudication_state"] == "PENDING"

    # 4. Customer A can list & download own evidence
    r_list_a = client.get(f"/v1/evidence?ticket_id={ticket_id}", headers=cust_a)
    assert r_list_a.status_code == 200
    assert r_list_a.json()["count"] == 1

    r_dl_a = client.get(f"/v1/evidence/{ev_id}/download", headers=cust_a)
    assert r_dl_a.status_code == 200
    assert r_dl_a.content == pdf_bytes
    assert r_dl_a.headers["x-evidence-sha256"] == expected_sha

    # 5. Customer B is isolated (404) & Admin is blocked by RBAC-05 (403)
    assert client.get(f"/v1/evidence/{ev_id}/download", headers=cust_b).status_code == 404
    assert client.get(f"/v1/evidence/{ev_id}/download", headers=admin_hdr).status_code == 403
    assert client.get("/v1/evidence", headers=admin_hdr).status_code == 403

    # 6. Complaint Officer can download & adjudicate evidence
    r_dl_off = client.get(f"/v1/evidence/{ev_id}/download", headers=officer)
    assert r_dl_off.status_code == 200 and r_dl_off.content == pdf_bytes

    r_adj = client.patch(
        f"/v1/evidence/{ev_id}/adjudicate",
        json={"decision": "ACCEPTED", "note": "Mutasi cocok dengan log transaksi"},
        headers=officer,
    )
    assert r_adj.status_code == 200, r_adj.text
    assert r_adj.json()["adjudication_state"] == "ACCEPTED"
    assert r_adj.json()["state"] == "VERIFIED"

    # 7. BR-EV-04: AI metadata_view hides filename and file content
    meta = EvSvc.metadata_view([r_adj.json()])
    assert meta == [{"evidence_id": ev_id, "state": "VERIFIED", "adjudication": "ACCEPTED", "provenance_al": "AL1"}]
    assert "original_filename" not in meta[0]
