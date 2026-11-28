from __future__ import annotations

import datetime

from sqlalchemy import Boolean, DateTime, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...core.db import Base


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


class ChannelIdentityBindingRow(Base):
    __tablename__ = "channel_identity_bindings"
    __table_args__ = (UniqueConstraint("tenant_id", "channel", "sender_identifier", name="uq_channel_identity"),)

    binding_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(30), index=True)
    channel: Mapped[str] = mapped_column(String(20), default="EMAIL")
    sender_identifier: Mapped[str] = mapped_column(String(320), index=True)
    customer_id: Mapped[str] = mapped_column(String(60), index=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CanonicalEmailMessageRow(Base):
    __tablename__ = "canonical_email_message"

    message_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(30), index=True)
    tenant_id: Mapped[str] = mapped_column(String(30), index=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(250), nullable=True, unique=True)
    sender_identifier: Mapped[str] = mapped_column(String(320))
    subject: Mapped[str] = mapped_column(String(998))
    attachments: Mapped[list] = mapped_column(JSON, default=list)
    timestamp: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_now)
    assurance_level: Mapped[str] = mapped_column(String(3), default="AL0")
    reply_delivery: Mapped[str | None] = mapped_column(String(12), nullable=True)


class EmailChannelResultRow(Base):
    __tablename__ = "email_channel_result"

    message_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    reply_content: Mapped[str] = mapped_column(Text)
    requires_step_up: Mapped[bool] = mapped_column(Boolean, default=False)
    required_assurance: Mapped[str | None] = mapped_column(String(3), nullable=True)


class EmailOtpChallengeRow(Base):
    __tablename__ = "email_otp_challenge"

    challenge_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(30), index=True)
    channel_session_id: Mapped[str] = mapped_column(String(30), index=True)
    tenant_id: Mapped[str] = mapped_column(String(30), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(40))
    required_assurance: Mapped[str] = mapped_column(String(3))
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    verified_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
