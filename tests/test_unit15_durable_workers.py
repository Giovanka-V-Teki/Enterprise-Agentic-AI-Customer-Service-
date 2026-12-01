"""Unit 15 — Durable outbox DLQ, truthful notifications, and observable worker tests."""
from __future__ import annotations

import os
import time
import uuid

from fastapi.testclient import TestClient
from jose import jwt

from app.core.db import SessionLocal
from app.main import app
from app.modules import outbox as Outbox
from app.modules.models import CaseRow, CrmOutboxRow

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


def test_outbox_idempotent_enqueue_dead_letter_and_requeue():
    tid = f"TNT-U15-{uuid.uuid4().hex[:6]}"
    case_id = f"CAS-U15-{uuid.uuid4().hex[:6]}"
    hdr = _token("supervisor", "SUP-U15", tid)

    db = SessionLocal()
    try:
        db.add(
            CaseRow(
                case_id=case_id,
                tenant_id=tid,
                customer_reference=f"REF-{uuid.uuid4().hex[:6]}",
                category="DISPUTE",
                severity_proposed="HIGH",
            )
        )
        db.commit()

        # Idempotent enqueue twice -> only 1 outbox row
        Outbox.enqueue(db, "CASE", case_id, {"case_id": case_id})
        Outbox.enqueue(db, "CASE", case_id, {"case_id": case_id})
        count = db.query(CrmOutboxRow).filter_by(object_type="CASE", object_id=case_id).count()
        assert count == 1

        # Simulate CRM outage until DEAD_LETTER after MAX_ATTEMPTS
        Outbox.CRM_AVAILABLE["value"] = False
        try:
            for _ in range(Outbox.MAX_ATTEMPTS):
                res = Outbox.drain(db, tenant_id=tid)
            assert res["dead_letter"] == 1
            assert res["pending"] == 0
        finally:
            Outbox.CRM_AVAILABLE["value"] = True
    finally:
        db.close()

    # Status shows dead_letter=1
    r_st = client.get("/internal/outbox-status", headers=hdr)
    assert r_st.status_code == 200
    assert r_st.json()["dead_letter"] == 1

    # Requeue moves DEAD_LETTER back to PENDING, then drain delivers it
    r_req = client.post("/internal/outbox-requeue", headers=hdr)
    assert r_req.status_code == 200
    assert r_req.json()["requeued"] == 1
    assert r_req.json()["pending"] == 1

    r_dr = client.post("/internal/outbox-drain", headers=hdr)
    assert r_dr.status_code == 200
    assert r_dr.json()["sent"] == 1
    assert r_dr.json()["dead_letter"] == 0


def test_truthful_notification_delivery_and_idempotency():
    tid = f"TNT-U15-NTF-{uuid.uuid4().hex[:6]}"
    hdr = _token("supervisor", "SUP-NTF", tid)

    # Unconfigured channel must NOT fake success
    r_sms = client.post(
        "/v1/notifications",
        headers=hdr,
        json={"channel": "REGISTERED_SMS", "target": "+628123456789", "idempotency_key": "idem-sms-1"},
    )
    assert r_sms.status_code == 200
    body_sms = r_sms.json()
    assert body_sms["state"] == "UNSUPPORTED_CHANNEL"
    assert body_sms["replayed"] is False

    # Idempotent replay returns exact same notification_id
    r_sms2 = client.post(
        "/v1/notifications",
        headers=hdr,
        json={"channel": "REGISTERED_SMS", "target": "+628123456789", "idempotency_key": "idem-sms-1"},
    )
    assert r_sms2.status_code == 200
    assert r_sms2.json()["notification_id"] == body_sms["notification_id"]
    assert r_sms2.json()["replayed"] is True

    # Unreachable SMTP host must persist FAILED (no fake-success)
    old_host = os.environ.get("EMAIL_SMTP_HOST")
    old_port = os.environ.get("EMAIL_SMTP_PORT")
    os.environ["EMAIL_SMTP_HOST"] = "127.0.0.1"
    os.environ["EMAIL_SMTP_PORT"] = "1"
    try:
        r_mail = client.post(
            "/v1/notifications",
            headers=hdr,
            json={"channel": "REGISTERED_EMAIL", "target": "user@example.test", "idempotency_key": "idem-mail-fail"},
        )
        assert r_mail.status_code == 200
        assert r_mail.json()["state"] == "FAILED"
        assert r_mail.json()["last_error"]
    finally:
        if old_host is None:
            os.environ.pop("EMAIL_SMTP_HOST", None)
        else:
            os.environ["EMAIL_SMTP_HOST"] = old_host
        if old_port is None:
            os.environ.pop("EMAIL_SMTP_PORT", None)
        else:
            os.environ["EMAIL_SMTP_PORT"] = old_port

    # Recent notifications list includes both persisted deliveries
    r_rec = client.get("/v1/notifications/recent", headers=hdr)
    assert r_rec.status_code == 200
    assert len(r_rec.json()["items"]) >= 2


def test_observable_background_worker_run_and_status():
    tid = f"TNT-U15-WRK-{uuid.uuid4().hex[:6]}"
    hdr = _token("supervisor", "SUP-WRK", tid)

    r_run = client.post("/internal/workers/run", headers=hdr)
    assert r_run.status_code == 200
    body = r_run.json()
    assert body["sla_tick"]["status"] == "OK"
    assert body["outbox_drain"]["status"] == "OK"

    r_st = client.get("/internal/workers/status", headers=hdr)
    assert r_st.status_code == 200
    st = r_st.json()
    assert len(st["recent_runs"]) >= 2
    assert {r["worker_name"] for r in st["recent_runs"]} >= {"sla_tick", "outbox_drain"}
