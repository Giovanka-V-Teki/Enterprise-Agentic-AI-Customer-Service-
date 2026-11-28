import uuid
from email.message import EmailMessage

import pytest

from app.core.db import Base, SessionLocal, engine
from app.core.ids import new_id
from app.modules import models, models_a  # noqa: F401
from app.modules.conversation import ingest
from app.modules.email_channel import models as email_models
from app.modules.email_channel import service
from app.modules.email_channel.email_adapter import conversation_subject, parse_rfc822, validate_attachments
from app.modules.email_channel.schemas import EmailInboundRequest
from app.modules.models_a import ChannelSessionRow, ConversationRow


@pytest.fixture(autouse=True)
def setup_db(monkeypatch):
    Base.metadata.create_all(bind=engine)
    monkeypatch.setattr(service, "send_email", lambda *args, **kwargs: None)
    monkeypatch.setattr(service.Orc, "run_turn", lambda *args, **kwargs: {
        "reply": "Thanks, your email was received.", "assurance_level": "AL0",
    })
    yield


def test_unrecognized_sender_starts_anonymous_email_session():
    db = SessionLocal()
    try:
        sender = f"unknown-{uuid.uuid4().hex[:8]}@example.test"
        result = service.inbound(db, EmailInboundRequest.model_validate({
            "from": sender, "subject": "Service question", "body": "Hello support",
        }), "TNT-TEST", "COR-EMAIL-TEST")
        conversation = db.query(ConversationRow).filter_by(
            conversation_id=result["message"].conversation_id).one()
        session = db.query(ChannelSessionRow).filter_by(
            conversation_id=conversation.conversation_id, channel="EMAIL").one()
        assert conversation.customer_id is None
        assert result["message"].channel == "email"
        assert result["message"].assurance_level == session.assurance_level == "AL0"
        assert result["reply_delivery"] == "sent"
    finally:
        db.close()


def test_verified_email_binding_resolves_customer_without_copying_web_assurance():
    db = SessionLocal()
    try:
        sender = f"verified-{uuid.uuid4().hex[:8]}@example.test"
        customer_id = f"CUS-{uuid.uuid4().hex[:10]}"
        web = ingest(db, "WEB_CHAT", sender, "hello", claimed_customer_id=customer_id, tenant="TNT-TEST")
        web_session = db.query(ChannelSessionRow).filter_by(
            conversation_id=web["conversation_id"], channel="WEB_CHAT").one()
        web_session.assurance_level = "AL3"
        db.add(email_models.ChannelIdentityBindingRow(binding_id=new_id("turn"), tenant_id="TNT-TEST",
            channel="EMAIL", sender_identifier=sender, customer_id=customer_id,
            verified=True, verified_at=service._now()))
        db.commit()
        result = service.inbound(db, EmailInboundRequest.model_validate({
            "from": sender, "subject": "Follow up", "body": "Thanks",
        }), "TNT-TEST", "COR-EMAIL-TEST")
        assert result["message"].conversation_id == web["conversation_id"]
        email_session = db.query(ChannelSessionRow).filter_by(
            conversation_id=web["conversation_id"], channel="EMAIL").one()
        assert email_session.assurance_level == "AL1"
        assert web_session.assurance_level == "AL3"
        email_session.assurance_level = "AL2"
        db.commit()
        service.inbound(db, EmailInboundRequest.model_validate({
            "from": sender, "subject": "[CONV-" + web["conversation_id"] + "] Continue", "body": "Continue securely",
        }), "TNT-TEST", "COR-EMAIL-TEST")
        assert email_session.assurance_level == "AL2"
    finally:
        db.close()


def test_provider_message_retry_is_idempotent():
    db = SessionLocal()
    try:
        payload = EmailInboundRequest.model_validate({"from": f"retry-{uuid.uuid4().hex[:8]}@example.test",
            "subject": "Retry", "body": "Same message", "provider_message_id": uuid.uuid4().hex})
        first = service.inbound(db, payload, "TNT-TEST", "COR-EMAIL-TEST")
        retry = service.inbound(db, payload, "TNT-TEST", "COR-EMAIL-TEST")
        assert first["message"].message_id == retry["message"].message_id
        assert retry["replayed"] is True
    finally:
        db.close()


def test_rfc822_adapter_and_conversation_subject_token():
    raw = EmailMessage()
    raw["From"] = "Customer <customer@example.test>"
    raw["To"] = "support@example.test"
    raw["Subject"] = "Need help"
    raw["Message-ID"] = "<unique@example.test>"
    raw.set_content("Plain email body")
    parsed = parse_rfc822(raw.as_bytes())
    assert parsed.from_ == "customer@example.test"
    assert parsed.body.strip() == "Plain email body"
    assert parsed.provider_message_id == "<unique@example.test>"
    assert conversation_subject("Need help", "CNV-ABC").startswith("[CONV-CNV-ABC]")


def test_executable_attachments_are_rejected():
    with pytest.raises(ValueError):
        validate_attachments([{"filename": "payload.exe", "content_type": "application/octet-stream",
                               "size_bytes": 1}])


def test_attachment_mime_and_content_signature_are_checked():
    with pytest.raises(ValueError):
        validate_attachments([{"filename": "claim.pdf", "content_type": "application/pdf",
                               "size_bytes": 4, "content_base64": "VEVYVA=="}])
    assert validate_attachments([{"filename": "claim.pdf", "content_type": "application/pdf",
        "size_bytes": 5, "content_base64": "JVBERi0="}])[0]["filename"] == "claim.pdf"


def test_sensitive_email_turn_requires_session_bound_otp(monkeypatch):
    db = SessionLocal()
    delivered = []
    try:
        monkeypatch.setenv("JWT_SIGNING_KEY", "email-test-signing-key-at-least-32")
        monkeypatch.setattr(service.Orc, "run_turn", lambda *args, **kwargs: {
            "reply": "A verification code is required.",
            "verification_required": {"method": "STEP_UP_OTP", "required_assurance": "AL2"},
        })
        monkeypatch.setattr(service, "send_email", lambda to, subject, body: delivered.append((to, subject, body)))
        sender = f"otp-{uuid.uuid4().hex[:8]}@example.test"
        customer_id = f"CUS-{uuid.uuid4().hex[:10]}"
        db.add(email_models.ChannelIdentityBindingRow(binding_id=new_id("turn"), tenant_id="TNT-TEST",
            channel="EMAIL", sender_identifier=sender, customer_id=customer_id,
            verified=True, verified_at=service._now()))
        db.commit()
        result = service.inbound(db, EmailInboundRequest.model_validate({
            "from": sender, "subject": "Block my card", "body": "Please block my card",
        }), "TNT-TEST", "COR-EMAIL-OTP")
        assert result["requires_step_up"] is True
        assert result["required_assurance"] == "AL2"
        challenge = service.issue_stepup(db, result["message"].conversation_id, "TNT-TEST",
                                         "SENSITIVE_REQUEST", "COR-EMAIL-OTP")
        code = delivered[-1][2].split("code is ", 1)[1].split(".", 1)[0]
        verified = service.verify_stepup(db, result["message"].conversation_id,
            challenge["challenge_id"], code, "TNT-TEST", "COR-EMAIL-OTP")
        assert verified["verified"] is True
        assert verified["assurance_level"] == "AL2"
    finally:
        db.close()
