from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _valid_email(value: str) -> str:
    import re
    value = value.strip().lower()
    if len(value) > 320 or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", value):
        raise ValueError("valid email address required")
    return value


class EmailAttachment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=120)
    size_bytes: int = Field(ge=0, le=10 * 1024 * 1024)
    content_base64: str | None = Field(default=None, max_length=14 * 1024 * 1024)

    @field_validator("filename")
    @classmethod
    def safe_filename(cls, value: str) -> str:
        if "/" in value or "\\" in value or "\x00" in value:
            raise ValueError("filename must not contain a path")
        return value.strip()


class EmailInboundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_: str = Field(alias="from", min_length=3, max_length=320)
    subject: str = Field(min_length=1, max_length=998)
    body: str = Field(min_length=1, max_length=100_000)
    provider_message_id: str | None = Field(default=None, max_length=250)
    attachments: list[EmailAttachment] = Field(default_factory=list, max_length=10)
    received_at: datetime | None = None

    @field_validator("subject", "body")
    @classmethod
    def non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @field_validator("from_")
    @classmethod
    def valid_sender(cls, value: str) -> str:
        return _valid_email(value)


class CanonicalMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: str
    conversation_id: str
    channel: Literal["email"] = "email"
    sender_identifier: str
    subject: str
    content: str
    attachments: list[EmailAttachment] = Field(default_factory=list)
    timestamp: datetime
    assurance_level: Literal["AL0", "AL1", "AL2", "AL3"] = "AL0"

    @field_validator("sender_identifier")
    @classmethod
    def valid_sender(cls, value: str) -> str:
        return _valid_email(value)


class EmailInboundResponse(BaseModel):
    message: CanonicalMessage
    reply: str
    reply_delivery: Literal["sent", "failed"]
    requires_step_up: bool
    required_assurance: Literal["AL2", "AL3"] | None = None


class StepUpChallengeRequest(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=30)
    purpose: str = Field(default="SENSITIVE_REQUEST", max_length=40)


class StepUpVerifyRequest(StepUpChallengeRequest):
    challenge_id: str = Field(min_length=1, max_length=40)
    code: str = Field(pattern=r"^\d{6}$")
