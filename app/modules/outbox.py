"""FR-CASE-001 AC2 + Unit 15: idempotent transactional outbox with retry & DEAD_LETTER."""
from __future__ import annotations

import datetime
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..core import audit as audit_svc
from ..core.ids import new_id
from .models import CrmOutboxRow

CRM_AVAILABLE = {"value": True}  # toggle chaos: sim-crm mati
MAX_ATTEMPTS = 5


def tenant_query(db: Session, tenant_id: str):
    from .models import CaseRow, TicketRow
    cases = select(CaseRow.case_id).where(CaseRow.tenant_id == tenant_id)
    tickets = select(TicketRow.ticket_id).where(TicketRow.tenant_id == tenant_id)
    return db.query(CrmOutboxRow).filter(
        or_(
            and_(CrmOutboxRow.object_type == "CASE", CrmOutboxRow.object_id.in_(cases)),
            and_(CrmOutboxRow.object_type == "TICKET", CrmOutboxRow.object_id.in_(tickets)),
        )
    )


def enqueue(db: Session, object_type: str, object_id: str, payload: dict, operation: str = "CREATE") -> str:
    """Idempotent enqueue: avoids duplicate outbox rows for the same (object_type, object_id, operation)."""
    existing = (
        db.query(CrmOutboxRow)
        .filter_by(object_type=object_type, object_id=object_id, operation=operation)
        .first()
    )
    if existing is not None:
        return object_id
    db.add(
        CrmOutboxRow(
            outbox_id=new_id("turn"),
            object_type=object_type,
            object_id=object_id,
            operation=operation,
            payload=payload,
            state="PENDING",
        )
    )
    db.commit()
    return object_id


def drain(
    db: Session,
    corr: str = "COR-OUTBOX",
    tenant_id: str = "TNT-TEST",
    max_attempts: int = MAX_ATTEMPTS,
) -> dict:
    sent, failed, dead_lettered = 0, 0, 0
    rows = tenant_query(db, tenant_id).filter_by(state="PENDING").all()
    for r in rows:
        r.attempts += 1
        if CRM_AVAILABLE["value"]:
            r.state = "SENT"
            r.last_error = None
            r.sent_at = datetime.datetime.now(datetime.timezone.utc)
            sent += 1
            audit_svc.emit(
                tenant_id,
                corr,
                "SYSTEM",
                "outbox-worker",
                "crm.outbox_sent",
                "outbox",
                r.outbox_id,
                "outbox-worker",
            )
        else:
            r.last_error = "sim-crm unavailable"
            failed += 1
            if r.attempts >= max_attempts:
                r.state = "DEAD_LETTER"
                dead_lettered += 1
                audit_svc.emit(
                    tenant_id,
                    corr,
                    "SYSTEM",
                    "outbox-worker",
                    "crm.outbox_dead_letter",
                    "outbox",
                    r.outbox_id,
                    "outbox-worker",
                    reason=f"max_attempts={max_attempts}",
                    result="FAILED",
                    error_code="E_OUTBOX_DEAD_LETTER",
                )
    db.commit()
    pending = tenant_query(db, tenant_id).filter_by(state="PENDING").count()
    dead_letter = tenant_query(db, tenant_id).filter_by(state="DEAD_LETTER").count()
    return {
        "sent": sent,
        "pending": pending,
        "failed_attempts": failed,
        "dead_lettered": dead_lettered,
        "dead_letter": dead_letter,
    }


def requeue_dead_letters(db: Session, tenant_id: str = "TNT-TEST", corr: str = "COR-REQUEUE") -> dict:
    """Move DEAD_LETTER rows back to PENDING with reset attempts for controlled operator retry."""
    rows = tenant_query(db, tenant_id).filter_by(state="DEAD_LETTER").all()
    requeued = 0
    for r in rows:
        r.state = "PENDING"
        r.attempts = 0
        r.last_error = None
        requeued += 1
        audit_svc.emit(
            tenant_id,
            corr,
            "SYSTEM",
            "outbox-worker",
            "crm.outbox_requeued",
            "outbox",
            r.outbox_id,
            "outbox-worker",
        )
    db.commit()
    return {
        "requeued": requeued,
        "pending": tenant_query(db, tenant_id).filter_by(state="PENDING").count(),
        "dead_letter": tenant_query(db, tenant_id).filter_by(state="DEAD_LETTER").count(),
    }


def status_summary(db: Session, tenant_id: str = "TNT-TEST") -> dict:
    q = tenant_query(db, tenant_id)
    return {
        "pending": q.filter_by(state="PENDING").count(),
        "sent": q.filter_by(state="SENT").count(),
        "dead_letter": q.filter_by(state="DEAD_LETTER").count(),
    }
