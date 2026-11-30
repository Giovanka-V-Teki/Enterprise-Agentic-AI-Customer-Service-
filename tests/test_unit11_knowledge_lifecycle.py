"""Unit 11: Knowledge Lifecycle & Manager Workspace tests."""
import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from app.core.db import Base, SessionLocal, engine
from app.main import app
from app.modules import knowledge as KmSvc
from app.modules.models_a import KnowledgeDocumentRow
from tests.auth_helpers import auth_headers

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_km_env(monkeypatch):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with tempfile.TemporaryDirectory() as tmpdir:
        monkeypatch.setattr(KmSvc, "UPLOAD_DIR", tmpdir)
        yield


def test_article_draft_review_publish_archive_lifecycle_and_retrieval():
    km_headers = auth_headers("knowledge_manager", "km-u11-1")
    agent_headers = auth_headers("cs_agent", "agent-u11-1")

    # 1. Create DRAFT article — must NOT appear in retrieval
    r_create = client.post(
        "/v1/knowledge/articles",
        json={
            "title": "Kebijakan Transfer Valas U11",
            "body": "Biaya transfer valas korporasi adalah Rp50.000 per transaksi.",
            "language": "id",
            "access_level": "CUSTOMER",
            "expires_at": "2030-12-31T23:59:59Z",
            "status": "DRAFT",
        },
        headers=km_headers,
    )
    assert r_create.status_code == 200, r_create.text
    aid = r_create.json()["article_id"]
    vid = r_create.json()["version_id"]
    assert r_create.json()["status"] == "DRAFT"

    r_search_draft = client.get("/v1/knowledge/search", params={"q": "transfer valas korporasi"}, headers=agent_headers)
    assert r_search_draft.status_code == 200
    assert r_search_draft.json()["zero_result"] is True

    # 2. Direct DRAFT -> PUBLISHED must be rejected (must go through IN_REVIEW)
    r_skip = client.post(
        f"/v1/knowledge/articles/{aid}/versions/{vid}/transition",
        json={"target_status": "PUBLISHED"},
        headers=km_headers,
    )
    assert r_skip.status_code == 409, r_skip.text
    assert r_skip.json()["error_code"] == "E_INVALID_TRANSITION"

    # 3. DRAFT -> IN_REVIEW -> PUBLISHED
    r_rev = client.post(
        f"/v1/knowledge/articles/{aid}/versions/{vid}/transition",
        json={"target_status": "IN_REVIEW", "note": "siap ditinjau"},
        headers=km_headers,
    )
    assert r_rev.status_code == 200, r_rev.text
    assert r_rev.json()["status"] == "IN_REVIEW"

    r_pub = client.post(
        f"/v1/knowledge/articles/{aid}/versions/{vid}/transition",
        json={"target_status": "PUBLISHED", "note": "disetujui publikasi"},
        headers=km_headers,
    )
    assert r_pub.status_code == 200, r_pub.text
    assert r_pub.json()["status"] == "PUBLISHED"

    # 4. Now retrieval returns exact article_id & version_id citation
    r_search_pub = client.get("/v1/knowledge/search", params={"q": "transfer valas korporasi", "audience": "customer"}, headers=agent_headers)
    assert r_search_pub.status_code == 200
    body_pub = r_search_pub.json()
    assert body_pub["zero_result"] is False
    assert any(c.get("article_id") == aid and c.get("version_id") == vid for c in body_pub["citations"])

    # 5. PUBLISHED -> ARCHIVED immediately removes from retrieval
    r_arch = client.post(
        f"/v1/knowledge/articles/{aid}/versions/{vid}/transition",
        json={"target_status": "ARCHIVED"},
        headers=km_headers,
    )
    assert r_arch.status_code == 200
    assert r_arch.json()["status"] == "ARCHIVED"

    r_search_arch = client.get("/v1/knowledge/search", params={"q": "transfer valas korporasi"}, headers=agent_headers)
    assert r_search_arch.json()["zero_result"] is True


def test_article_immutable_new_version_preserves_active_published_until_promoted():
    km_headers = auth_headers("knowledge_manager", "km-u11-2")
    # Publish v1
    r1 = client.post(
        "/v1/knowledge/articles",
        json={
            "title": "Tarif Kliring Nasional",
            "body": "Tarif kliring nasional lama adalah Rp2.900.",
            "access_level": "CUSTOMER",
            "expires_at": "2030-12-31T23:59:59Z",
            "status": "PUBLISHED",
        },
        headers=km_headers,
    ).json()
    aid, v1_id = r1["article_id"], r1["version_id"]

    # Create v2 DRAFT — v1 must remain active in search
    r2 = client.post(
        f"/v1/knowledge/articles/{aid}/versions",
        json={"body": "Tarif kliring nasional baru adalah Rp3.500.", "expires_at": "2031-12-31T23:59:59Z"},
        headers=km_headers,
    )
    assert r2.status_code == 200, r2.text
    v2_id = r2.json()["version_id"]
    assert r2.json()["version_no"] == 2
    assert r2.json()["status"] == "DRAFT"

    s_before = client.get("/v1/knowledge/search", params={"q": "tarif kliring nasional"}, headers=km_headers).json()
    assert s_before["results"][0]["version_id"] == v1_id
    assert "Rp2.900" in s_before["results"][0]["body"]

    # Review & publish v2 -> v1 archived, v2 becomes active
    assert client.post(f"/v1/knowledge/articles/{aid}/versions/{v2_id}/transition", json={"target_status": "IN_REVIEW"}, headers=km_headers).status_code == 200
    pub_v2 = client.post(f"/v1/knowledge/articles/{aid}/versions/{v2_id}/transition", json={"target_status": "PUBLISHED"}, headers=km_headers)
    assert pub_v2.status_code == 200
    versions_by_id = {v["version_id"]: v for v in pub_v2.json()["versions"]}
    assert versions_by_id[v1_id]["status"] == "ARCHIVED"
    assert versions_by_id[v2_id]["status"] == "PUBLISHED"
    assert versions_by_id[v2_id]["is_current"] is True

    s_after = client.get("/v1/knowledge/search", params={"q": "tarif kliring nasional"}, headers=km_headers).json()
    assert s_after["results"][0]["version_id"] == v2_id
    assert "Rp3.500" in s_after["results"][0]["body"]


def test_expired_article_version_cannot_be_published():
    km_headers = auth_headers("knowledge_manager", "km-u11-3")
    r = client.post(
        "/v1/knowledge/articles",
        json={
            "title": "Promo Lama Kadaluarsa",
            "body": "Promo ini sudah kadaluarsa.",
            "access_level": "CUSTOMER",
            "expires_at": "2020-01-01T00:00:00Z",
            "status": "DRAFT",
        },
        headers=km_headers,
    ).json()
    aid, vid = r["article_id"], r["version_id"]
    assert client.post(f"/v1/knowledge/articles/{aid}/versions/{vid}/transition", json={"target_status": "IN_REVIEW"}, headers=km_headers).status_code == 200
    r_pub = client.post(f"/v1/knowledge/articles/{aid}/versions/{vid}/transition", json={"target_status": "PUBLISHED"}, headers=km_headers)
    assert r_pub.status_code == 400
    assert r_pub.json()["customer_message_id"] == "KM.VERSION_EXPIRED"


def test_article_lifecycle_enforces_knowledge_write_role_and_tenant_isolation():
    km_a = auth_headers("knowledge_manager", "km-a", tenant="TNT-TEST")
    km_b = auth_headers("knowledge_manager", "km-b", tenant="TNT-OTHER")
    r = client.post(
        "/v1/knowledge/articles",
        json={"title": "Aturan Tenant A", "body": "Isi aturan tenant A.", "expires_at": "2030-01-01T00:00:00Z", "status": "DRAFT"},
        headers=km_a,
    ).json()
    aid, vid = r["article_id"], r["version_id"]

    # Non-knowledge_manager roles forbidden on version creation & transitions
    for bad_role, bad_id in [("cs_agent", "ag-1"), ("supervisor", "sp-1"), ("admin", "ad-1"), ("customer", "cu-1")]:
        h = auth_headers(bad_role, bad_id, tenant="TNT-TEST")
        assert client.post(f"/v1/knowledge/articles/{aid}/versions", json={"body": "x", "expires_at": "2030-01-01T00:00:00Z"}, headers=h).status_code == 403
        assert client.post(f"/v1/knowledge/articles/{aid}/versions/{vid}/transition", json={"target_status": "IN_REVIEW"}, headers=h).status_code == 403

    # Cross-tenant knowledge_manager gets 404
    assert client.get(f"/v1/knowledge/articles/{aid}", headers=km_b).status_code == 404
    assert client.post(f"/v1/knowledge/articles/{aid}/versions/{vid}/transition", json={"target_status": "IN_REVIEW"}, headers=km_b).status_code == 404


def test_document_archive_and_restore_lifecycle():
    staff_a = auth_headers("cs_agent", "agent-a", tenant="TNT-OTHER")
    staff_other = auth_headers("cs_agent", "agent-b", tenant="TNT-TEST")

    up = client.post(
        "/v1/knowledge/documents/upload",
        files={"file": ("kebijakan_giro.txt", b"Saldo minimum pembukaan rekening giro bisnis adalah Rp5.000.000.", "text/plain")},
        headers=staff_a,
    )
    assert up.status_code == 200, up.text
    doc_id = up.json()["document_id"]

    # Searchable when ready
    s1 = client.get("/v1/knowledge/search", params={"q": "rekening giro bisnis"}, headers=staff_a).json()
    assert s1["zero_result"] is False

    # Cross-tenant cannot archive
    assert client.post(f"/v1/knowledge/documents/{doc_id}/archive", headers=staff_other).status_code == 404

    # Archive excludes from search
    arch = client.post(f"/v1/knowledge/documents/{doc_id}/archive", headers=staff_a)
    assert arch.status_code == 200
    assert arch.json()["status"] == "archived"
    s2 = client.get("/v1/knowledge/search", params={"q": "rekening giro bisnis"}, headers=staff_a).json()
    assert s2["zero_result"] is True

    # Restore brings it back to ready and searchable; audit trail uses actual tenant TNT-OTHER
    rest = client.post(f"/v1/knowledge/documents/{doc_id}/restore", headers=staff_a)
    assert rest.status_code == 200
    assert rest.json()["status"] == "ready"
    s3 = client.get("/v1/knowledge/search", params={"q": "rekening giro bisnis"}, headers=staff_a).json()
    assert s3["zero_result"] is False

    det = client.get(f"/v1/knowledge/documents/{doc_id}", headers=staff_a).json()
    actions = [ev["action"] for ev in det["audit_events"]]
    assert "knowledge.document.archived" in actions
    assert "knowledge.document.restored" in actions
    assert all(ev["tenant_id"] == "TNT-OTHER" for ev in det["audit_events"])

    # Truthful indexing check: an archived doc with 0 chunks cannot be restored to ready
    db = SessionLocal()
    try:
        zero_doc = KnowledgeDocumentRow(
            document_id="DOC-ZERO-CHUNK",
            tenant_id="TNT-OTHER",
            title="Empty",
            original_filename="empty.pdf",
            file_path="",
            file_size=10,
            mime_type="application/pdf",
            file_hash="abc",
            status="archived",
            chunk_count=0,
        )
        db.add(zero_doc)
        db.commit()
    finally:
        db.close()
    r_zero = client.post("/v1/knowledge/documents/DOC-ZERO-CHUNK/restore", headers=staff_a)
    assert r_zero.status_code == 409
    assert r_zero.json()["customer_message_id"] == "KM.NOT_INDEXED"


def test_retrieval_audience_simulation_and_internal_filtering():
    km = auth_headers("knowledge_manager", "km-aud-1")
    client.post(
        "/v1/knowledge/articles",
        json={
            "title": "Prosedur Eskalasi Internal Khusus",
            "body": "Kode rahasia eskalasi internal adalah ESC-9988.",
            "access_level": "INTERNAL",
            "expires_at": "2030-12-31T23:59:59Z",
            "status": "PUBLISHED",
        },
        headers=km,
    )
    client.post(
        "/v1/knowledge/articles",
        json={
            "title": "Panduan Layanan Publik",
            "body": "Layanan nasabah tersedia 24 jam melalui kanal resmi.",
            "access_level": "CUSTOMER",
            "expires_at": "2030-12-31T23:59:59Z",
            "status": "PUBLISHED",
        },
        headers=km,
    )

    # Customer audience hides INTERNAL
    pub = client.get("/v1/knowledge/search", params={"q": "kode rahasia eskalasi internal", "audience": "customer"}, headers=km).json()
    assert pub["zero_result"] is True

    # Internal audience exposes INTERNAL to staff
    internal = client.get("/v1/knowledge/search", params={"q": "kode rahasia eskalasi internal", "audience": "internal"}, headers=km).json()
    assert internal["zero_result"] is False
    assert any("ESC-9988" in r["body"] for r in internal["results"])

    # Customer role cannot call search with audience=internal
    cust = auth_headers("customer", "cust-1")
    assert client.get("/v1/knowledge/search", params={"q": "layanan", "audience": "internal"}, headers=cust).status_code == 403
