from __future__ import annotations

import hmac
import os

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.orm import Session

from ...core.db import SessionLocal
from ...core.errors import AppError
from ...core.rbac import get_principal
from . import service
from .email_adapter import parse_rfc822
from .schemas import EmailInboundRequest, StepUpChallengeRequest, StepUpVerifyRequest

router = APIRouter(prefix="/api/v1/channels/email", tags=["email-channel"])
EMAIL_STAFF_ROLES = {"cs_agent", "supervisor"}


async def require_email_staff(request: Request, permission: str) -> dict:
    principal = await get_principal(request)
    if principal.get("role") not in EMAIL_STAFF_ROLES or permission not in principal.get("permissions", set()):
        raise AppError("E_PROHIBITED", f"email workspace requires {permission}")
    return principal


async def require_email_reader(request: Request):
    return await require_email_staff(request, "conversation.read")


async def require_email_writer(request: Request):
    return await require_email_staff(request, "conversation.write")


@router.post("/inbound")
async def inbound(request: Request,
                  adapter_key: str | None = Header(default=None, alias="X-Email-Adapter-Key")):
    configured_key = os.getenv("EMAIL_ADAPTER_KEY", "")
    if configured_key and adapter_key and hmac.compare_digest(configured_key, adapter_key):
        tenant_id = os.getenv("EMAIL_TENANT_ID", "TNT-TEST")
    else:
        principal = await get_principal(request)
        if principal.get("role") not in EMAIL_STAFF_ROLES or "conversation.write" not in principal.get("permissions", set()):
            raise AppError("E_PROHIBITED", "email staff conversation permission required")
        tenant_id = principal["tenant_id"]
    raw = await request.body()
    if len(raw) > 15 * 1024 * 1024:
        raise AppError("E_VALIDATION", "email payload exceeds 15 MB", customer_message_id="EMAIL.TOO_LARGE")
    content_type = request.headers.get("content-type", "").lower()
    try:
        if "message/rfc822" in content_type:
            payload = parse_rfc822(raw)
        else:
            payload = EmailInboundRequest.model_validate_json(raw)
    except Exception as exc:
        raise AppError("E_VALIDATION", "email payload is invalid", customer_message_id="EMAIL.INVALID") from exc
    db: Session = SessionLocal()
    try:
        return service.inbound(db, payload, tenant_id, request.state.correlation_id)
    except ValueError as exc:
        raise AppError("E_VALIDATION", str(exc), customer_message_id="EMAIL.ATTACHMENT_INVALID") from exc
    finally:
        db.close()


@router.get("/threads")
def threads(ctx=Depends(require_email_reader)):
    db = SessionLocal()
    try:
        rows = (db.query(service.CanonicalEmailMessageRow.conversation_id,
                         service.CanonicalEmailMessageRow.timestamp)
                .filter_by(tenant_id=ctx["tenant_id"]).order_by(
                    service.CanonicalEmailMessageRow.timestamp.desc()).limit(100).all())
        seen = set()
        items = []
        for row in rows:
            if row.conversation_id in seen:
                continue
            seen.add(row.conversation_id)
            items.append({"conversation_id": row.conversation_id, "last_activity_at": row.timestamp})
        return {"items": items}
    finally:
        db.close()


@router.get("/threads/{conversation_id}")
def thread(conversation_id: str, ctx=Depends(require_email_reader)):
    db = SessionLocal()
    try:
        return service.thread(db, ctx["tenant_id"], conversation_id)
    finally:
        db.close()


@router.post("/step-up/challenge")
def stepup_challenge(payload: StepUpChallengeRequest, request: Request,
                     ctx=Depends(require_email_writer)):
    db = SessionLocal()
    try:
        return service.issue_stepup(db, payload.conversation_id, ctx["tenant_id"],
                                    payload.purpose, request.state.correlation_id)
    finally:
        db.close()


@router.post("/step-up/verify")
def stepup_verify(payload: StepUpVerifyRequest, request: Request,
                  ctx=Depends(require_email_writer)):
    db = SessionLocal()
    try:
        return service.verify_stepup(db, payload.conversation_id, payload.challenge_id,
                                     payload.code, ctx["tenant_id"], "email-step-up")
    finally:
        db.close()
