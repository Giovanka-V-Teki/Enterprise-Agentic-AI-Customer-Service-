"""Unit 13 — Management Metrics & Reporting API and aggregation tests."""
from __future__ import annotations

import datetime
import time
import uuid

from fastapi.testclient import TestClient
from jose import jwt

from app.core.db import SessionLocal
from app.main import app
from app.modules.models import CaseRow, HandoffRow, QaReviewRow, SlaRecordRow, TicketRow
from app.modules.models_a import ConversationRow

client = TestClient(app)


def _token(role: str, actor_id: str, tenant_id: str = "TNT-U13") -> dict[str, str]:
    import os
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


def test_management_metrics_role_authorization():
    # Allowed: management and supervisor
    r_mgmt = client.get("/v1/analytics/overview", headers=_token("management", "MGMT-1", "TNT-U13-AUTH"))
    assert r_mgmt.status_code == 200
    r_sup = client.get("/v1/analytics/overview", headers=_token("supervisor", "SUP-1", "TNT-U13-AUTH"))
    assert r_sup.status_code == 200

    # Denied: customer, cs_agent, admin, qa_analyst
    for role in ("customer", "cs_agent", "admin", "qa_analyst"):
        r = client.get("/v1/analytics/overview", headers=_token(role, f"U-{role}", "TNT-U13-AUTH"))
        assert r.status_code == 403, f"expected 403 for {role}, got {r.status_code}"
        r_exp = client.get("/v1/analytics/export.csv?kind=cases", headers=_token(role, f"U-{role}", "TNT-U13-AUTH"))
        assert r_exp.status_code == 403


def test_empty_tenant_has_truthful_denominators_no_fabricated_ratios():
    r = client.get("/v1/analytics/overview?days=30", headers=_token("management", "MGMT-EMPTY", "TNT-U13-EMPTY"))
    assert r.status_code == 200
    body = r.json()
    assert body["window"]["label"] == "last_30d"
    assert body["operational"]["sla_started"] == 0
    assert body["operational"]["sla_attainment_ratio"] is None
    assert body["conversations"]["total"] == 0
    assert body["conversations"]["ai_containment_rate"] is None
    assert body["resolution"]["closed"] == 0
    assert body["resolution"]["reopen_rate"] is None
    assert body["handoff"]["total"] == 0
    assert body["handoff"]["complete_rate"] is None
    assert body["qa"]["n"] == 0
    assert body["qa"]["avg_total"] is None
    assert len(body["metric_definitions"]) >= 5


def test_management_overview_window_filtering_and_csv_export():
    tid = f"TNT-U13-{uuid.uuid4().hex[:6]}"
    now = datetime.datetime.now(datetime.timezone.utc)
    old = now - datetime.timedelta(days=45)

    db = SessionLocal()
    try:
        # 2 recent conversations (1 AI-contained, 1 handed off) + 1 old conversation
        c1 = f"CNV-R1-{uuid.uuid4().hex[:6]}"
        c2 = f"CNV-R2-{uuid.uuid4().hex[:6]}"
        c_old = f"CNV-O1-{uuid.uuid4().hex[:6]}"
        db.add_all([
            ConversationRow(conversation_id=c1, tenant_id=tid, origin_channel="WEB_CHAT", status="CLOSED", created_at=now),
            ConversationRow(conversation_id=c2, tenant_id=tid, origin_channel="EMAIL", status="HANDED_OFF", created_at=now),
            ConversationRow(conversation_id=c_old, tenant_id=tid, origin_channel="WEB_CHAT", status="CLOSED", created_at=old),
        ])
        db.add(
            HandoffRow(
                handoff_id=f"HND-{uuid.uuid4().hex[:6]}",
                tenant_id=tid,
                conversation_id=c2,
                reason_code="FRAUD_REPORT",
                priority_score=90,
                state="QUEUED",
                package_complete=True,
                queued_at=now,
            )
        )
        case_recent = f"CAS-R1-{uuid.uuid4().hex[:6]}"
        case_old = f"CAS-O1-{uuid.uuid4().hex[:6]}"
        db.add_all([
            CaseRow(
                case_id=case_recent,
                tenant_id=tid,
                customer_reference=f"REF-R-{uuid.uuid4().hex[:6]}",
                category="DISPUTE",
                sub_category="CARD",
                severity_proposed="HIGH",
                status="CLOSED",
                reopen_count=1,
                logged_at=now,
            ),
            CaseRow(
                case_id=case_old,
                tenant_id=tid,
                customer_reference=f"REF-O-{uuid.uuid4().hex[:6]}",
                category="FEE",
                sub_category="ADMIN",
                severity_proposed="LOW",
                status="CLOSED",
                reopen_count=0,
                logged_at=old,
            ),
        ])
        db.add(
            SlaRecordRow(
                sla_id=f"SLA-{uuid.uuid4().hex[:6]}",
                tenant_id=tid,
                object_type="CASE",
                object_id=case_recent,
                started_at=now,
                first_response_due_at=now + datetime.timedelta(hours=1),
                resolution_due_at=now + datetime.timedelta(hours=4),
                state="RUNNING",
            )
        )
        db.add(
            QaReviewRow(
                review_id=f"QAR-{uuid.uuid4().hex[:6]}",
                item_id=case_recent,
                reviewer_id="QA-1",
                total=72,
                auto_fail=False,
                created_at=now,
            )
        )
        db.commit()
    finally:
        db.close()

    hdr = _token("management", "MGMT-DATA", tid)

    # 30-day window excludes 45-day-old records
    r30 = client.get("/v1/analytics/overview?days=30", headers=hdr)
    assert r30.status_code == 200
    d30 = r30.json()
    assert d30["operational"]["cases_total"] == 1
    assert d30["operational"]["sla_started"] == 1
    assert d30["operational"]["sla_attainment_ratio"] == 1.0
    assert d30["conversations"]["total"] == 2
    assert d30["conversations"]["ai_contained"] == 1
    assert d30["conversations"]["handed_off"] == 1
    assert d30["conversations"]["ai_containment_rate"] == 0.5
    assert d30["conversations"]["by_channel"]["EMAIL"] == 1
    assert d30["handoff"]["total"] == 1
    assert d30["handoff"]["by_reason"]["FRAUD_REPORT"] == 1
    assert d30["qa"]["n"] == 1
    assert d30["qa"]["avg_total"] == 72.0

    # All-time includes both recent and old cases
    r_all = client.get("/v1/analytics/overview", headers=hdr)
    assert r_all.status_code == 200
    assert r_all.json()["operational"]["cases_total"] == 2
    assert r_all.json()["conversations"]["total"] == 3

    # CSV export respects days=30 filter
    csv_30 = client.get("/v1/analytics/export.csv?kind=cases&days=30", headers=hdr)
    assert csv_30.status_code == 200
    assert case_recent in csv_30.text
    assert case_old not in csv_30.text

    csv_summary = client.get("/v1/analytics/export.csv?kind=summary&days=30", headers=hdr)
    assert csv_summary.status_code == 200
    assert "ai_containment_rate" in csv_summary.text
