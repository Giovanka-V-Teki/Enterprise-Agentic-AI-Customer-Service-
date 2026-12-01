"""Unit 15 — Durable, idempotent notification delivery (no fake-success)."""
from __future__ import annotations

import datetime
from email.message import EmailMessage
import os
import smtplib
from typing import Any

from sqlalchemy.orm import Session

from ..core import audit as audit_svc
from ..core.errors import AppError
from ..core.ids import new_id
from .models import NotificationDeliveryRow


def _send_smtp(target: str, subject: str, body: str) -> tuple[bool, str | None]:
    host = os.getenv("EMAIL_SMTP_HOST", "").strip()
    port = int(os.getenv("EMAIL_SMTP_PORT", "1025") or 1025)
    sender = os.getenv("EMAIL_FROM", "support@eaics.local").strip() or "support@eaics.local"
    if not host:
        return False, "EMAIL_SMTP_HOST is not configured"
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = target
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(host, port, timeout=5) as smtp:
            smtp.send_message(msg)
        return True, None
    except Exception as exc:  # noqa: BLE001
        return False, f"SMTP delivery failed ({host}:{port}): {exc}"


def _serialize(row: NotificationDeliveryRow, replayed: bool = False) -> dict[str, Any]:
    return {
        "notification_id": row.notification_id,
        "channel": row.channel,
        "target": row.target,
        "state": row.state,
        "provider": row.provider,
        "attempts": row.attempts,
        "last_error": row.last_error,
        "idempotency_key": row.idempotency_key,
        "replayed": replayed,
        "sent_at": row.sent_at.isoformat(timespec="seconds") if row.sent_at else None,
        "created_at": row.created_at.isoformat(timespec="seconds") if row.created_at else None,
    }


def send_notification(
    db: Session,
    *,
    tenant_id: str,
    actor_id: str,
    actor_type: str,
    corr: str,
    channel: str,
    target: str,
    subject: str = "Notifikasi Layanan EAICS",
    body: str = "Ini adalah notifikasi resmi dari layanan EAICS.",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    ch = str(channel or "").strip().upper()
    if not ch.startswith("REGISTERED_"):
        raise AppError(
            "E_VALIDATION",
            "only REGISTERED_* channels allowed",
            customer_message_id="NOTIF.CHANNEL_INVALID",
        )
    tgt = str(target or "").strip()
    if not tgt:
        raise AppError(
            "E_VALIDATION",
            "notification target is required",
            customer_message_id="NOTIF.TARGET_REQUIRED",
        )

    idem = str(idempotency_key or "").strip() or None
    if idem:
        existing = (
            db.query(NotificationDeliveryRow)
            .filter_by(tenant_id=tenant_id, idempotency_key=idem)
            .first()
        )
        if existing is not None:
            return _serialize(existing, replayed=True)

    nid = new_id("turn").replace("TRN-", "NTF-", 1)
    now = datetime.datetime.now(datetime.timezone.utc)

    if ch == "REGISTERED_EMAIL":
        ok, err = _send_smtp(tgt, subject, body)
        state = "SENT" if ok else "FAILED"
        provider = "smtp"
        sent_at = now if ok else None
    else:
        ok = False
        err = f"Provider for channel {ch} is not configured on this deployment"
        state = "UNSUPPORTED_CHANNEL"
        provider = "unconfigured"
        sent_at = None

    row = NotificationDeliveryRow(
        notification_id=nid,
        tenant_id=tenant_id,
        idempotency_key=idem,
        channel=ch,
        target=tgt,
        subject=subject[:200],
        body=body,
        state=state,
        provider=provider,
        attempts=1,
        last_error=err,
        created_at=now,
        sent_at=sent_at,
    )
    db.add(row)
    db.commit()

    audit_svc.emit(
        tenant_id,
        corr,
        actor_type,
        actor_id,
        "notification.dispatched",
        "notification",
        nid,
        "notification-service",
        reason=f"channel={ch},state={state}",
        result="OK" if ok else "FAILED",
        error_code=None if ok else ("E_CHANNEL_UNSUPPORTED" if state == "UNSUPPORTED_CHANNEL" else "E_DELIVERY_FAILED"),
    )
    return _serialize(row, replayed=False)


def list_recent(db: Session, tenant_id: str, limit: int = 20) -> list[dict[str, Any]]:
    capped = max(1, min(int(limit or 20), 100))
    rows = (
        db.query(NotificationDeliveryRow)
        .filter_by(tenant_id=tenant_id)
        .order_by(NotificationDeliveryRow.created_at.desc())
        .limit(capped)
        .all()
    )
    return [_serialize(r) for r in rows]
