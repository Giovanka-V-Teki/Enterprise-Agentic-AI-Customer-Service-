"""Tests for Telegram omnichannel webhook, hybrid vector RAG, and DB-backed Corebank tools."""
from __future__ import annotations

import os
from fastapi.testclient import TestClient

from app.core.db import SessionLocal
from app.main import app
from app.modules import corebank as CorebankSvc
from app.modules import knowledge as KmSvc
from app.modules.models_a import BankCardRow


def test_telegram_webhook_and_status(monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret-123")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    client = TestClient(app)

    st = client.get("/v1/channels/telegram/status")
    assert st.status_code == 200
    assert st.json()["channel"] == "TELEGRAM"

    bad = client.post(
        "/v1/channels/telegram/webhook",
        json={"message": {"message_id": 1, "chat": {"id": 999}, "from": {"id": 999, "username": "budi"}, "text": "Halo"}},
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
    )
    assert bad.status_code == 401

    ok = client.post(
        "/v1/channels/telegram/webhook",
        json={"message": {"message_id": 101, "chat": {"id": 999}, "from": {"id": 999, "username": "budi"}, "text": "Halo"}},
        headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret-123"},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["ok"] is True
    assert body["channel"] == "TELEGRAM"
    assert body["turn"]["reply"]
    assert body["delivery"]["delivery_status"] == "SIMULATED_NO_TOKEN"


def test_hybrid_vector_rag_retrieval_and_guardrail():
    db = SessionLocal()
    try:
        KmSvc.publish_article(
            db,
            "Panduan Biaya BI-FAST",
            "Transfer antar bank menggunakan BI-FAST dikenakan tarif Rp2.500 per transaksi.",
            ["INFO_PRODUCT_POLICY"],
            "PUBLIC",
            {"actor_type": "STAFF", "actor_id": "STAFF-KM-001"},
            "COR-VEC-1",
            tenant_id="TNT-VEC-TEST",
        )
        hit = KmSvc.search(db, "berapa ongkos transfer bi-fast antar bank", tenant_id="TNT-VEC-TEST")
        assert hit["zero_result"] is False
        assert len(hit["results"]) >= 1
        assert hit["results"][0]["retrieval_mode"] == "hybrid_vector"
        assert "vector_score" in hit["results"][0]

        miss = KmSvc.search(db, "siapa presiden planet mars tahun 3000", tenant_id="TNT-VEC-TEST")
        assert miss["zero_result"] is True
    finally:
        db.close()


def test_corebank_db_persistence():
    db = SessionLocal()
    try:
        acct = CorebankSvc.account_lookup_db(db, "TNT-CORE-TEST", "CUST-CORE-1", "****4821", "COR-CB-1")
        assert acct["balance_minor"] == 12500000
        assert acct["currency"] == "IDR"

        txns = CorebankSvc.transaction_lookup_db(db, "TNT-CORE-TEST", "CUST-CORE-1", None, False, "COR-CB-2")
        assert txns["count"] >= 2

        blk = CorebankSvc.card_block_db(db, "TNT-CORE-TEST", "CUST-CORE-1", "4821", "TEMP_BLOCK", "COR-CB-3")
        assert blk["status"] == "TEMP_BLOCKED"

        lim = CorebankSvc.card_limit_update_db(db, "TNT-CORE-TEST", "CUST-CORE-1", "4821", 7500000, "COR-CB-4")
        assert lim["daily_limit"] == 7500000

        row = db.query(BankCardRow).filter_by(tenant_id="TNT-CORE-TEST", customer_id="CUST-CORE-1", last4="4821").first()
        assert row is not None
        assert row.status == "TEMP_BLOCKED"
        assert row.daily_limit == 7500000
    finally:
        db.close()
