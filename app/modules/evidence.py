"""FR-EV-001..007. BR-EV-01: tolak deskripsi generik. BR-EV-04: AI hanya metadata.

Phase 2: Durable multipart file upload, SHA-256 integrity hashing, tenant/owner-scoped
retrieval/download, and Complaint Officer / Supervisor adjudication.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import secrets
from sqlalchemy.orm import Session

from ..core import audit as audit_svc
from ..core.errors import AppError
from ..core.ids import new_id
from .models import CaseRow, EvidenceFileRow, TicketRow
from .models_a import ConversationRow

GENERIC = {"bukti", "dokumen", "berkas bukti", "evidence", "document"}

ALLOWED_MIME_TYPES: dict[str, str] = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
}
MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB


def _storage_dir() -> pathlib.Path:
    root = pathlib.Path(os.getenv("EVIDENCE_STORAGE_DIR", "data/evidence"))
    root.mkdir(parents=True, exist_ok=True)
    return root


def _sanitize_filename(name: str | None) -> str:
    base = pathlib.PurePath(name or "evidence").name.strip()
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_", ".", " ") else "_" for ch in base).strip()
    return (cleaned or "evidence")[:200]


def serialize_evidence(row: EvidenceFileRow) -> dict:
    return {
        "evidence_id": row.evidence_id,
        "tenant_id": row.tenant_id,
        "case_id": row.case_id,
        "ticket_id": row.ticket_id,
        "conversation_id": row.conversation_id,
        "uploaded_by": row.uploaded_by,
        "uploaded_by_type": row.uploaded_by_type,
        "original_filename": row.original_filename,
        "content_type": row.content_type,
        "file_size_bytes": row.file_size_bytes,
        "sha256_hash": row.sha256_hash,
        "description": row.description,
        "state": row.state,
        "adjudication_state": row.adjudication_state,
        "adjudication_note": row.adjudication_note,
        "provenance_al": row.provenance_al,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "download_url": f"/v1/evidence/{row.evidence_id}/download",
    }


def create_request(case_id: str, items: list[dict], reason: str, due_at: str | None,
                   ctx: dict, corr: str) -> dict:
    if not items:
        raise AppError("E_VALIDATION", "evidence items empty", customer_message_id="EVIDENCE.EMPTY",
                       details=[{"field": "items", "rule": "MIN_ITEMS_1"}])
    for i, it in enumerate(items):
        desc = (it.get("description") or "").strip()
        if len(desc) < 20 or desc.lower() in GENERIC:
            raise AppError("E_VALIDATION", "Evidence item description is too generic",
                           customer_message_id="EVIDENCE.TOO_GENERIC",
                           details=[{"field": f"items[{i}].description", "rule": "MIN_SPECIFICITY"}])
    er_id = new_id("evidence_request")
    audit_svc.emit(ctx.get("tenant_id", "TNT-TEST"), corr, ctx["actor_type"], ctx["actor_id"], "evidence.requested",
                   "evidence_request", er_id, "evidence-svc", conversation_id=None, reason=reason)
    return {"evidence_request_id": er_id, "upload_target_hint": "/v1/evidence/upload", "due_at": due_at}


def _verify_links_and_ownership(
    db: Session,
    *,
    tenant_id: str,
    customer_owner_id: str | None,
    case_id: str | None,
    ticket_id: str | None,
    conversation_id: str | None,
) -> tuple[str | None, str | None, str | None]:
    resolved_case = case_id or None
    resolved_ticket = ticket_id or None
    resolved_conv = conversation_id or None

    if resolved_case:
        c = db.query(CaseRow).filter_by(case_id=resolved_case, tenant_id=tenant_id).first()
        if not c or (customer_owner_id and c.customer_id != customer_owner_id):
            raise AppError("E_NOT_FOUND", "case not found", customer_message_id="CASE.NOT_FOUND")
        if not resolved_conv and c.origin_conversation_id:
            resolved_conv = c.origin_conversation_id

    if resolved_ticket:
        t = db.query(TicketRow).filter_by(ticket_id=resolved_ticket, tenant_id=tenant_id).first()
        if not t or (customer_owner_id and t.customer_id != customer_owner_id):
            raise AppError("E_NOT_FOUND", "ticket not found", customer_message_id="TICKET.NOT_FOUND")
        if not resolved_conv and t.conversation_id:
            resolved_conv = t.conversation_id
        if not resolved_case and t.case_id:
            resolved_case = t.case_id
        elif not resolved_case and t.conversation_id:
            linked_case = (
                db.query(CaseRow)
                .filter_by(origin_conversation_id=t.conversation_id, tenant_id=tenant_id)
                .order_by(CaseRow.logged_at.desc())
                .first()
            )
            if linked_case:
                resolved_case = linked_case.case_id

    if resolved_conv:
        conv = db.query(ConversationRow).filter_by(conversation_id=resolved_conv, tenant_id=tenant_id).first()
        if not conv or (customer_owner_id and conv.customer_id != customer_owner_id):
            raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")

    return resolved_case, resolved_ticket, resolved_conv


def save_evidence_file(
    db: Session,
    *,
    tenant_id: str,
    uploaded_by: str,
    uploaded_by_type: str,
    original_filename: str | None,
    content_type: str | None,
    data_bytes: bytes,
    case_id: str | None = None,
    ticket_id: str | None = None,
    conversation_id: str | None = None,
    description: str = "",
    provenance_al: str = "AL1",
    corr: str = "",
) -> dict:
    if not data_bytes:
        raise AppError("E_VALIDATION", "evidence file is empty", customer_message_id="EVIDENCE.FILE_EMPTY")
    if len(data_bytes) > MAX_FILE_BYTES:
        raise AppError(
            "E_VALIDATION",
            f"evidence file exceeds maximum size of {MAX_FILE_BYTES // (1024 * 1024)} MB",
            customer_message_id="EVIDENCE.FILE_TOO_LARGE",
        )

    mime = (content_type or "").split(";")[0].strip().lower()
    if mime not in ALLOWED_MIME_TYPES:
        raise AppError(
            "E_VALIDATION",
            f"unsupported file type: {mime or 'unknown'} (allowed: PDF, PNG, JPG, WEBP)",
            customer_message_id="EVIDENCE.UNSUPPORTED_TYPE",
        )
    canonical_mime = "image/jpeg" if mime == "image/jpg" else mime
    ext = ALLOWED_MIME_TYPES[mime]
    safe_name = _sanitize_filename(original_filename)

    customer_owner = uploaded_by if uploaded_by_type == "CUSTOMER" else None
    resolved_case, resolved_ticket, resolved_conv = _verify_links_and_ownership(
        db,
        tenant_id=tenant_id,
        customer_owner_id=customer_owner,
        case_id=case_id,
        ticket_id=ticket_id,
        conversation_id=conversation_id,
    )

    ev_id = f"EVD-{secrets.token_hex(6).upper()}"
    sha256_hash = hashlib.sha256(data_bytes).hexdigest()
    target_path = _storage_dir() / f"{ev_id}{ext}"
    target_path.write_bytes(data_bytes)

    row = EvidenceFileRow(
        evidence_id=ev_id,
        tenant_id=tenant_id,
        case_id=resolved_case,
        ticket_id=resolved_ticket,
        conversation_id=resolved_conv,
        uploaded_by=uploaded_by,
        uploaded_by_type=uploaded_by_type,
        original_filename=safe_name,
        content_type=canonical_mime,
        file_size_bytes=len(data_bytes),
        sha256_hash=sha256_hash,
        storage_path=str(target_path),
        description=(description or "").strip()[:1000],
        state="UPLOADED",
        adjudication_state="PENDING",
        provenance_al=provenance_al or "AL1",
    )
    db.add(row)
    db.commit()

    audit_svc.emit(
        tenant_id,
        corr,
        uploaded_by_type,
        uploaded_by,
        "evidence.uploaded",
        "evidence_file",
        ev_id,
        "evidence-svc",
        conversation_id=resolved_conv,
        after={
            "case_id": resolved_case,
            "ticket_id": resolved_ticket,
            "content_type": canonical_mime,
            "file_size_bytes": len(data_bytes),
            "sha256_hash": sha256_hash,
        },
    )
    return serialize_evidence(row)


def _customer_can_access_row(db: Session, row: EvidenceFileRow, customer_id: str) -> bool:
    if row.uploaded_by == customer_id and row.uploaded_by_type == "CUSTOMER":
        return True
    if row.case_id:
        c = db.query(CaseRow).filter_by(case_id=row.case_id, tenant_id=row.tenant_id).first()
        if c and c.customer_id == customer_id:
            return True
    if row.ticket_id:
        t = db.query(TicketRow).filter_by(ticket_id=row.ticket_id, tenant_id=row.tenant_id).first()
        if t and t.customer_id == customer_id:
            return True
    if row.conversation_id:
        conv = db.query(ConversationRow).filter_by(conversation_id=row.conversation_id, tenant_id=row.tenant_id).first()
        if conv and conv.customer_id == customer_id:
            return True
    return False


def list_evidence(
    db: Session,
    *,
    tenant_id: str,
    case_id: str | None = None,
    ticket_id: str | None = None,
    conversation_id: str | None = None,
    customer_owner_id: str | None = None,
) -> list[dict]:
    q = db.query(EvidenceFileRow).filter_by(tenant_id=tenant_id)
    if case_id:
        q = q.filter_by(case_id=case_id)
    if ticket_id:
        q = q.filter_by(ticket_id=ticket_id)
    if conversation_id:
        q = q.filter_by(conversation_id=conversation_id)
    rows = q.order_by(EvidenceFileRow.created_at.desc()).limit(100).all()
    if customer_owner_id:
        rows = [r for r in rows if _customer_can_access_row(db, r, customer_owner_id)]
    return [serialize_evidence(r) for r in rows]


def get_evidence_for_download(
    db: Session,
    *,
    evidence_id: str,
    tenant_id: str,
    customer_owner_id: str | None = None,
) -> tuple[EvidenceFileRow, bytes]:
    row = db.query(EvidenceFileRow).filter_by(evidence_id=evidence_id, tenant_id=tenant_id).first()
    if not row:
        raise AppError("E_NOT_FOUND", "evidence not found", customer_message_id="EVIDENCE.NOT_FOUND")
    if customer_owner_id and not _customer_can_access_row(db, row, customer_owner_id):
        raise AppError("E_NOT_FOUND", "evidence not found", customer_message_id="EVIDENCE.NOT_FOUND")
    path = pathlib.Path(row.storage_path)
    if not path.is_file():
        raise AppError("E_NOT_FOUND", "stored evidence file missing", customer_message_id="EVIDENCE.FILE_MISSING")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != row.sha256_hash:
        raise AppError("E_INTERNAL", "evidence integrity checksum mismatch", customer_message_id="EVIDENCE.CORRUPT")
    return row, data


def adjudicate_evidence(
    db: Session,
    *,
    evidence_id: str,
    tenant_id: str,
    decision: str,
    note: str,
    ctx: dict,
    corr: str,
) -> dict:
    dec = (decision or "").strip().upper()
    if dec not in ("ACCEPTED", "REJECTED"):
        raise AppError("E_VALIDATION", "decision must be ACCEPTED or REJECTED", customer_message_id="EVIDENCE.DECISION_INVALID")
    row = db.query(EvidenceFileRow).filter_by(evidence_id=evidence_id, tenant_id=tenant_id).first()
    if not row:
        raise AppError("E_NOT_FOUND", "evidence not found", customer_message_id="EVIDENCE.NOT_FOUND")
    row.adjudication_state = dec
    row.state = "VERIFIED" if dec == "ACCEPTED" else "REJECTED"
    row.adjudication_note = (note or "").strip()[:1000] or None
    db.commit()
    audit_svc.emit(
        tenant_id,
        corr,
        ctx["actor_type"],
        ctx["actor_id"],
        "evidence.adjudicated",
        "evidence_file",
        row.evidence_id,
        "evidence-svc",
        conversation_id=row.conversation_id,
        after={"adjudication_state": row.adjudication_state, "state": row.state},
    )
    return serialize_evidence(row)


def metadata_view(evidence_items: list[dict]) -> list[dict]:
    """FR-EV-004: AI hanya terima metadata, tanpa konten/nama file nasabah."""
    return [
        {
            "evidence_id": e.get("evidence_id"),
            "state": e.get("state"),
            "adjudication": e.get("adjudication_state", "PENDING"),
            "provenance_al": e.get("provenance_al"),
        }
        for e in evidence_items
    ]
