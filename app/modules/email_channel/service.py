from __future__ import annotations

import datetime
import hashlib
import hmac
import os
import re
import secrets
import smtplib

from sqlalchemy.orm import Session

from ...core.errors import AppError
from ...core.ids import new_id
from .. import conversation as ConvSvc
from .. import auth as AuthSvc
from .. import orchestrator as Orc
from ..models_a import ChannelSessionRow, ConversationRow, MessageRow
from .email_adapter import conversation_subject, send_email, validate_attachments
from .models import (CanonicalEmailMessageRow, ChannelIdentityBindingRow,
                     EmailChannelResultRow, EmailOtpChallengeRow)
from .schemas import CanonicalMessage, EmailInboundRequest

CONV_TOKEN = re.compile(r"\[CONV-([A-Za-z0-9-]{1,30})\]", re.IGNORECASE)


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _binding(db: Session, tenant_id: str, sender: str):
    return db.query(ChannelIdentityBindingRow).filter_by(
        tenant_id=tenant_id, channel="EMAIL", sender_identifier=sender.lower(), verified=True
    ).one_or_none()


def _email_session(db: Session, conversation_id: str) -> ChannelSessionRow:
    session = (db.query(ChannelSessionRow).filter_by(conversation_id=conversation_id, channel="EMAIL")
               .order_by(ChannelSessionRow.started_at.desc()).first())
    if not session:
        raise AppError("E_UNAVAILABLE", "email session could not be created")
    return session


def inbound(db: Session, payload: EmailInboundRequest, tenant_id: str, corr: str) -> dict:
    attachments = validate_attachments([item.model_dump() for item in payload.attachments])
    sender = payload.from_.lower()
    # Provider retries are idempotent and never invoke the orchestrator twice.
    if payload.provider_message_id:
        prior = db.query(CanonicalEmailMessageRow).filter_by(provider_message_id=payload.provider_message_id).first()
        if prior:
            if prior.tenant_id != tenant_id:
                raise AppError("E_CONFLICT", "message identifier already used")
            message = db.query(MessageRow).filter_by(message_id=prior.message_id).one()
            previous_result = db.query(EmailChannelResultRow).filter_by(message_id=prior.message_id).first()
            return {"message": CanonicalMessage(message_id=prior.message_id, conversation_id=prior.conversation_id,
                    sender_identifier=prior.sender_identifier, subject=prior.subject, content=message.content,
                    attachments=prior.attachments, timestamp=prior.timestamp, assurance_level=prior.assurance_level),
                    "reply": previous_result.reply_content if previous_result else "",
                    "reply_delivery": prior.reply_delivery or "failed",
                    "requires_step_up": previous_result.requires_step_up if previous_result else False,
                    "required_assurance": previous_result.required_assurance if previous_result else None,
                    "replayed": True}

    binding = _binding(db, tenant_id, sender)
    customer_id = binding.customer_id if binding else None
    token_match = CONV_TOKEN.search(payload.subject)
    conversation_id = token_match.group(1) if token_match else None
    if conversation_id:
        existing = db.query(ConversationRow).filter_by(conversation_id=conversation_id, tenant_id=tenant_id).first()
        if not existing or (existing.customer_id and existing.customer_id != customer_id):
            raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")

    ingest_result = ConvSvc.ingest(
        db, "EMAIL", sender, payload.body, payload.provider_message_id, payload.subject,
        {"actor_type": "EMAIL_ADAPTER", "actor_id": "email-adapter"}, corr,
        tenant=tenant_id, claimed_customer_id=customer_id, conversation_id=conversation_id,
    )
    conv_id = ingest_result["conversation_id"]
    email_session = _email_session(db, conv_id)
    AuthSvc.check_session(email_session)
    # Email assurance belongs only to this channel session. Never copy WEB_CHAT AL.
    if binding and email_session.assurance_level == "AL0":
        email_session.assurance_level = "AL1"
        email_session.al_method = ["VERIFIED_EMAIL_BINDING"]
        email_session.al_established_at = _now()
    db.commit()

    message_row = db.query(MessageRow).filter_by(message_id=ingest_result["message_id"]).one()
    created_at = payload.received_at or message_row.occurred_at or _now()
    canonical_row = CanonicalEmailMessageRow(
        message_id=message_row.message_id, conversation_id=conv_id, tenant_id=tenant_id,
        provider_message_id=payload.provider_message_id, sender_identifier=sender,
        subject=payload.subject, attachments=attachments, timestamp=created_at,
        assurance_level=email_session.assurance_level,
    )
    db.add(canonical_row)
    db.commit()

    # The canonical email event uses the same official LangGraph decision loop as other channels.
    result = Orc.run_turn(db, conv_id, payload.body, corr, channel="EMAIL", tenant_id=tenant_id,
                          authenticated=bool(binding))
    verification = result.get("verification_required") or {}
    requires_step_up = bool(result.get("stepup_required") or verification.get("method") == "STEP_UP_OTP")
    required = (result.get("verification_required") or {}).get("required_assurance") or result.get("stepup_required")
    reply = result.get("reply") or "Email Anda telah diterima dan ditambahkan ke percakapan ini."
    delivery = "sent"
    try:
        send_email(sender, conversation_subject(payload.subject, conv_id), reply)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        delivery = "failed"
        # Leave the inbound and assistant reply persisted; report delivery failure explicitly.
        import logging
        logging.getLogger("eaics.email").warning("email_reply_delivery_failed conversation_id=%s error_type=%s", conv_id, type(exc).__name__)
    canonical_row.reply_delivery = delivery
    required_level = required if requires_step_up and required in ("AL2", "AL3") else ("AL2" if requires_step_up else None)
    db.add(EmailChannelResultRow(message_id=message_row.message_id, reply_content=reply,
        requires_step_up=requires_step_up, required_assurance=required_level))
    db.commit()
    canonical = CanonicalMessage(
        message_id=message_row.message_id, conversation_id=conv_id, sender_identifier=sender,
        subject=payload.subject, content=payload.body, attachments=attachments,
        timestamp=created_at, assurance_level=email_session.assurance_level,
    )
    return {"message": canonical, "reply": reply, "reply_delivery": delivery,
            "requires_step_up": requires_step_up,
            "required_assurance": required_level,
            "replayed": False}


def thread(db: Session, tenant_id: str, conversation_id: str) -> dict:
    conversation = db.query(ConversationRow).filter_by(conversation_id=conversation_id, tenant_id=tenant_id).first()
    if not conversation:
        raise AppError("E_NOT_FOUND", "conversation not found")
    records = (db.query(MessageRow).filter_by(conversation_id=conversation_id, channel="EMAIL")
               .order_by(MessageRow.sequence_no.asc()).all())
    metadata = {row.message_id: row for row in db.query(CanonicalEmailMessageRow).filter_by(
        conversation_id=conversation_id, tenant_id=tenant_id).all()}
    return {"conversation_id": conversation_id, "assurance_level": _email_session(db, conversation_id).assurance_level,
            "messages": [{"message_id": row.message_id, "direction": row.direction,
                "sender_identifier": metadata[row.message_id].sender_identifier if row.message_id in metadata else row.author_id,
                "subject": metadata[row.message_id].subject if row.message_id in metadata else "Re: email",
                "content": row.content, "attachments": metadata[row.message_id].attachments if row.message_id in metadata else [],
                "timestamp": row.occurred_at, "channel": "email"} for row in records]}


def issue_stepup(db: Session, conversation_id: str, tenant_id: str, purpose: str, corr: str) -> dict:
    conversation = db.query(ConversationRow).filter_by(conversation_id=conversation_id, tenant_id=tenant_id).first()
    if not conversation:
        raise AppError("E_NOT_FOUND", "conversation not found")
    session = _email_session(db, conversation_id)
    binding = db.query(ChannelIdentityBindingRow).filter_by(
        tenant_id=tenant_id, customer_id=conversation.customer_id, channel="EMAIL", verified=True).first()
    if not binding:
        raise AppError("E_UNAVAILABLE", "no verified email destination is available")
    now = _now()
    recent = db.query(EmailOtpChallengeRow).filter(
        EmailOtpChallengeRow.conversation_id == conversation_id,
        EmailOtpChallengeRow.tenant_id == tenant_id,
        EmailOtpChallengeRow.expires_at >= now - datetime.timedelta(minutes=10),
    ).count()
    if recent >= 3:
        raise AppError("E_RATE_LIMIT", "verification messages are temporarily limited",
                       customer_message_id="AUTH.LOCKED")
    code = f"{secrets.randbelow(1_000_000):06d}"
    required = "AL3" if purpose.upper() in {"HIGH_RISK", "T4", "AL3"} else "AL2"
    challenge_id = new_id("turn")
    # Keep purpose + salt within the existing VARCHAR(40) column.
    salt = secrets.token_hex(8)
    pepper = os.getenv("EMAIL_OTP_PEPPER") or os.getenv("JWT_SIGNING_KEY", "")
    if len(pepper) < 32:
        raise AppError("E_UNAVAILABLE", "email OTP secret is not configured")
    db.add(EmailOtpChallengeRow(challenge_id=challenge_id, conversation_id=conversation_id,
        channel_session_id=session.channel_session_id, tenant_id=tenant_id,
        code_hash=hmac.new(pepper.encode(), f"{salt}:{code}".encode(), hashlib.sha256).hexdigest(),
        purpose=f"{purpose.upper()}:{salt}", required_assurance=required,
        expires_at=now + datetime.timedelta(minutes=5)))
    db.commit()
    send_email(binding.sender_identifier, f"Verification code for [CONV-{conversation_id}]", f"Your verification code is {code}. It expires in 5 minutes.")
    return {"challenge_id": challenge_id, "conversation_id": conversation_id,
            "expires_in": 300, "delivery": "sent", "required_assurance": required}


def verify_stepup(db: Session, conversation_id: str, challenge_id: str, code: str,
                  tenant_id: str, corr: str) -> dict:
    session = _email_session(db, conversation_id)
    challenge = db.query(EmailOtpChallengeRow).filter_by(
        challenge_id=challenge_id, conversation_id=conversation_id, tenant_id=tenant_id,
        channel_session_id=session.channel_session_id).first()
    if not challenge or challenge.verified_at or challenge.expires_at.replace(tzinfo=datetime.timezone.utc) < _now():
        raise AppError("E_VALIDATION", "challenge is invalid or expired", customer_message_id="AUTH.CHALLENGE_INVALID")
    if challenge.attempts >= 3:
        raise AppError("E_RATE_LIMIT", "too many verification attempts", customer_message_id="AUTH.LOCKED")
    challenge.attempts += 1
    pepper = os.getenv("EMAIL_OTP_PEPPER") or os.getenv("JWT_SIGNING_KEY", "")
    if len(pepper) < 32:
        raise AppError("E_UNAVAILABLE", "email OTP secret is not configured")
    salt = challenge.purpose.rsplit(":", 1)[-1]
    digest = hmac.new(pepper.encode(), f"{salt}:{code}".encode(), hashlib.sha256).hexdigest()
    valid = hmac.compare_digest(challenge.code_hash, digest)
    if not valid:
        db.commit()
        return {"verified": False, "attempts_remaining": 3 - challenge.attempts,
                "assurance_level": session.assurance_level}
    now = _now()
    challenge.verified_at = now
    session.assurance_level = challenge.required_assurance
    session.al_method = ["EMAIL_OTP"]
    session.al_established_at = now
    session.al_expires_at = now + datetime.timedelta(minutes=15 if session.assurance_level == "AL2" else 5)
    db.commit()
    return {"verified": True, "assurance_level": session.assurance_level,
            "expires_at": session.al_expires_at.isoformat()}
