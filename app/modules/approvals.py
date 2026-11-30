"""FR-ORC-005 + FR-WS-005 gerbang persetujuan persisten & batas eksekusi terverifikasi.

BR-ORC-07 mengikat keputusan ke snapshot argumen; RBAC-02 melarang self-approval.
Status GRANTED tidak berarti eksekusi sudah berjalan sampai eksekusi terverifikasi berhasil.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from ..core import audit as audit_svc
from ..core.errors import AppError
from ..core.ids import new_id
from ..core.rbac import assert_not_self_approval
from . import corebank as Sim
from . import tool_gateway as Gw
from .models import ApprovalRow

ALLOWED_RISK_CLASSES = {"WRITE_LOW", "WRITE_MEDIUM", "WRITE_HIGH"}

_APPROVAL_EXECUTION_COLUMNS = {
    "execution_status": "VARCHAR(20) DEFAULT 'NOT_EXECUTED'",
    "executed_by": "VARCHAR(60)",
    "executed_at": "TIMESTAMP",
    "execution_result": "JSON",
    "execution_error": "TEXT",
    "execution_correlation_id": "VARCHAR(40)",
}


def ensure_approval_execution_columns(bind_engine) -> None:
    """Safely add Unit 10 execution columns to an existing approval table."""
    inspector = inspect(bind_engine)
    if not inspector.has_table("approval"):
        return
    existing = {col["name"] for col in inspector.get_columns("approval")}
    missing = [name for name in _APPROVAL_EXECUTION_COLUMNS if name not in existing]
    if not missing:
        return
    with bind_engine.begin() as conn:
        for col_name in missing:
            col_ddl = _APPROVAL_EXECUTION_COLUMNS[col_name]
            conn.execute(text(f"ALTER TABLE approval ADD COLUMN {col_name} {col_ddl}"))


def canonical_hash(args: dict) -> str:
    """Compute canonical SHA-256 hash for immutable argument snapshot."""
    return hashlib.sha256(
        json.dumps(args or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _h(args: dict) -> str:
    return canonical_hash(args)


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _as_dict(
    row: ApprovalRow,
    now: datetime | None = None,
    audit_events: list[dict] | None = None,
) -> dict:
    ref_now = now or datetime.now(timezone.utc)
    expires = _normalize_utc(row.expires_at)
    is_expired = ref_now >= expires
    remaining_seconds = max(0, int((expires - ref_now).total_seconds()))
    exec_status = row.execution_status or "NOT_EXECUTED"

    if row.decision is None:
        effective_state = "EXPIRED" if is_expired else "PENDING"
    elif row.decision == "DENIED":
        effective_state = "DENIED"
    elif exec_status == "EXECUTED":
        effective_state = "EXECUTED"
    elif exec_status == "FAILED":
        effective_state = "EXECUTION_FAILED"
    elif is_expired:
        effective_state = "GRANTED_EXPIRED"
    else:
        effective_state = "GRANTED_AWAITING_EXECUTION"

    data = {
        "approval_id": row.approval_id,
        "conversation_id": row.conversation_id,
        "requested_by": row.requested_by,
        "tool_name": row.tool_name,
        "arguments_snapshot": row.arguments_snapshot,
        "arguments_hash": row.arguments_hash,
        "justification": row.justification,
        "risk_class": row.risk_class,
        "decision": row.decision,
        "approver_id": row.approver_id,
        "decision_comment": row.decision_comment,
        "requested_at": _normalize_utc(row.requested_at).isoformat(),
        "expires_at": expires.isoformat(),
        "decided_at": _normalize_utc(row.decided_at).isoformat() if row.decided_at else None,
        "execution_status": exec_status,
        "executed_by": row.executed_by,
        "executed_at": _normalize_utc(row.executed_at).isoformat() if row.executed_at else None,
        "execution_result": row.execution_result,
        "execution_error": row.execution_error,
        "execution_correlation_id": row.execution_correlation_id,
        "is_expired": is_expired,
        "remaining_seconds": remaining_seconds,
        "effective_state": effective_state,
        "can_decide": row.decision is None and not is_expired,
        "can_execute": row.decision == "GRANTED" and not is_expired and exec_status != "EXECUTED",
    }
    if audit_events is not None:
        data["audit_events"] = audit_events
    return data


def request_approval(
    db: Session,
    conversation_id: str,
    tool_name: str,
    args: dict,
    justification: str,
    risk: str,
    ctx: dict,
    corr: str,
    ttl_hours: int = 4,
) -> dict:
    clean_tool = (tool_name or "").strip()
    if not clean_tool:
        raise AppError("E_VALIDATION", "tool_name is required", customer_message_id="TOOL.NAME_REQUIRED")
    if clean_tool in Gw.PROHIBITED:
        raise AppError("E_PROHIBITED", f"tool {clean_tool} prohibited", customer_message_id="TOOL.PROHIBITED")
    if not isinstance(args, dict):
        raise AppError("E_VALIDATION", "args must be a JSON object", customer_message_id="APPROVAL.ARGS_INVALID")
    clean_risk = (risk or "WRITE_MEDIUM").strip().upper()
    if clean_risk not in ALLOWED_RISK_CLASSES:
        raise AppError(
            "E_VALIDATION",
            f"risk_class must be one of {sorted(ALLOWED_RISK_CLASSES)}",
            customer_message_id="APPROVAL.RISK_INVALID",
        )

    now = datetime.now(timezone.utc)
    tenant_id = ctx.get("tenant_id", "TNT-TEST")
    arg_hash = canonical_hash(args)
    row = ApprovalRow(
        approval_id=new_id("approval"),
        conversation_id=conversation_id,
        requested_by=ctx["actor_id"],
        tool_name=clean_tool,
        arguments_snapshot=args,
        arguments_hash=arg_hash,
        justification=(justification or "").strip(),
        risk_class=clean_risk,
        requested_at=now,
        expires_at=now + timedelta(hours=ttl_hours),
        execution_status="NOT_EXECUTED",
    )
    db.add(row)
    db.commit()
    audit_svc.emit(
        tenant_id,
        corr,
        ctx["actor_type"],
        ctx["actor_id"],
        "approval.requested",
        "approval",
        row.approval_id,
        "approval-svc",
        conversation_id=conversation_id,
        approval_id=row.approval_id,
        after={
            "tool_name": clean_tool,
            "risk_class": clean_risk,
            "arguments_hash": arg_hash,
            "expires_at": row.expires_at.isoformat(),
        },
    )
    return _as_dict(row, now=now)


def list_approvals(db: Session, state: str | None = None, tenant_id: str | None = None) -> list[dict]:
    query = db.query(ApprovalRow)
    if tenant_id is not None:
        from .models_a import ConversationRow

        query = query.join(
            ConversationRow, ApprovalRow.conversation_id == ConversationRow.conversation_id
        ).filter(ConversationRow.tenant_id == tenant_id)
    now = datetime.now(timezone.utc)
    rows = query.order_by(ApprovalRow.requested_at.desc()).all()
    items = [_as_dict(row, now=now) for row in rows]
    if not state or state == "all":
        return items
    if state == "pending":
        return [it for it in items if it["effective_state"] == "PENDING"]
    if state == "expired":
        return [it for it in items if it["effective_state"] in {"EXPIRED", "GRANTED_EXPIRED"}]
    if state == "AWAITING_EXECUTION":
        return [it for it in items if it["effective_state"] == "GRANTED_AWAITING_EXECUTION"]
    if state == "EXECUTED":
        return [it for it in items if it["execution_status"] == "EXECUTED"]
    if state == "FAILED":
        return [it for it in items if it["execution_status"] == "FAILED"]
    if state in {"GRANTED", "DENIED"}:
        return [it for it in items if it["decision"] == state]
    return items


def get_approval(
    db: Session,
    approval_id: str,
    tenant_id: str | None = None,
    include_audit: bool = False,
) -> dict:
    query = db.query(ApprovalRow).filter_by(approval_id=approval_id)
    if tenant_id is not None:
        from .models_a import ConversationRow

        query = query.join(
            ConversationRow, ApprovalRow.conversation_id == ConversationRow.conversation_id
        ).filter(ConversationRow.tenant_id == tenant_id)
    row = query.first()
    if row is None:
        raise AppError("E_NOT_FOUND", "approval not found", customer_message_id="APPROVAL.NOT_FOUND")
    events = audit_svc.for_object("approval", approval_id, tenant_id) if include_audit else None
    return _as_dict(row, audit_events=events)


def decide(
    db: Session,
    approval_id: str,
    decision: str,
    comment: str,
    ctx: dict,
    corr: str,
) -> dict:
    from .models_a import ConversationRow

    tenant_id = ctx["tenant_id"]
    row = (
        db.query(ApprovalRow)
        .join(ConversationRow, ApprovalRow.conversation_id == ConversationRow.conversation_id)
        .filter(ApprovalRow.approval_id == approval_id, ConversationRow.tenant_id == tenant_id)
        .first()
    )
    if row is None:
        raise AppError("E_NOT_FOUND", "approval not found", customer_message_id="APPROVAL.NOT_FOUND")
    approver_id = ctx["actor_id"]
    assert_not_self_approval(row.requested_by, approver_id)
    if row.decision is not None:
        raise AppError("E_CONFLICT", "approval already decided", customer_message_id="APPROVAL.ALREADY_DECIDED")
    if decision not in {"GRANTED", "DENIED"}:
        raise AppError("E_VALIDATION", "decision must be GRANTED or DENIED", customer_message_id="APPROVAL.DECISION_INVALID")
    if not comment or not comment.strip():
        raise AppError("E_VALIDATION", "comment required", customer_message_id="APPROVAL.COMMENT_REQUIRED")
    now = datetime.now(timezone.utc)
    expires = _normalize_utc(row.expires_at)
    if now >= expires:
        raise AppError("E_CONFLICT", "approval expired", customer_message_id="APPROVAL.EXPIRED")
    row.approver_id = approver_id
    row.decision = decision
    row.decision_comment = comment.strip()
    row.decided_at = now
    row.execution_status = "NOT_EXECUTED"
    db.commit()
    audit_svc.emit(
        tenant_id,
        corr,
        ctx["actor_type"],
        approver_id,
        f"approval.{decision.lower()}",
        "approval",
        approval_id,
        "approval-svc",
        conversation_id=row.conversation_id,
        approval_id=approval_id,
        after={
            "decision": decision,
            "comment": row.decision_comment,
            "arguments_hash": row.arguments_hash,
            "execution_status": row.execution_status,
        },
    )
    return _as_dict(row, now=now, audit_events=audit_svc.for_object("approval", approval_id, tenant_id))


def check_hash_for_execution(
    db: Session,
    approval_id: str,
    args_now: dict,
    tenant_id: str | None = None,
    expected_tool_name: str | None = None,
    expected_hash: str | None = None,
) -> ApprovalRow:
    query = db.query(ApprovalRow).filter_by(approval_id=approval_id)
    if tenant_id is not None:
        from .models_a import ConversationRow

        query = query.join(
            ConversationRow, ApprovalRow.conversation_id == ConversationRow.conversation_id
        ).filter(ConversationRow.tenant_id == tenant_id)
    row = query.first()
    if row is None:
        if tenant_id is not None and db.query(ApprovalRow).filter_by(approval_id=approval_id).first() is None:
            raise AppError("E_APPROVAL_REQUIRED", "no granted approval", customer_message_id="APPROVAL.REQUIRED")
        if tenant_id is not None:
            raise AppError("E_NOT_FOUND", "approval not found", customer_message_id="APPROVAL.NOT_FOUND")
        raise AppError("E_APPROVAL_REQUIRED", "no granted approval", customer_message_id="APPROVAL.REQUIRED")
    if row.decision != "GRANTED":
        raise AppError("E_APPROVAL_REQUIRED", "no granted approval", customer_message_id="APPROVAL.REQUIRED")
    if (row.execution_status or "NOT_EXECUTED") == "EXECUTED":
        raise AppError("E_CONFLICT", "approval already executed", customer_message_id="APPROVAL.ALREADY_EXECUTED")
    expires = _normalize_utc(row.expires_at)
    if datetime.now(timezone.utc) >= expires:
        raise AppError("E_APPROVAL_REQUIRED", "approval expired", customer_message_id="APPROVAL.EXPIRED")
    if expected_tool_name is not None and row.tool_name != expected_tool_name:
        raise AppError("E_APPROVAL_ARGS_MISMATCH", "tool_name mismatch", customer_message_id="APPROVAL.TOOL_MISMATCH")
    if expected_hash is not None and str(expected_hash).strip().lower() != row.arguments_hash.lower():
        raise AppError(
            "E_APPROVAL_ARGS_MISMATCH",
            "arguments hash mismatch",
            customer_message_id="APPROVAL.ARGS_MISMATCH",
        )
    if canonical_hash(args_now) != row.arguments_hash:
        raise AppError(
            "E_APPROVAL_ARGS_MISMATCH",
            "args changed after approval",
            customer_message_id="APPROVAL.ARGS_MISMATCH",
        )
    return row


def _dispatch_approved_tool(tool_name: str, args: dict, corr: str) -> dict:
    if tool_name == "customer_profile_lookup":
        return Sim.profile_lookup(args.get("customer_id", "?"), corr)
    if tool_name == "account_lookup":
        return Sim.account_lookup(args.get("ref", ""), corr)
    if tool_name == "transaction_lookup":
        return Sim.transaction_lookup(args.get("ref", ""), corr)
    if tool_name == "card_status_update":
        last4 = str(args.get("last4") or args.get("card_id") or "4821")
        action = str(args.get("action") or ("TEMP_BLOCK" if args.get("status") == "BLOCKED" else "TEMP_BLOCK"))
        return Sim.card_block(last4, action, corr)
    if tool_name == "card_limit_update":
        last4 = str(args.get("last4") or args.get("card_id") or "4821")
        daily_limit = args.get("daily_limit", 0)
        return Sim.card_limit_update(last4, daily_limit, corr)
    return {"ok": True, "tool_name": tool_name, "executed_args": args}


def execute_approval(
    db: Session,
    approval_id: str,
    args_now: dict,
    ctx: dict,
    corr: str,
    expected_hash: str | None = None,
) -> dict:
    if not isinstance(args_now, dict):
        raise AppError("E_VALIDATION", "arguments must be a JSON object", customer_message_id="APPROVAL.ARGS_INVALID")
    tenant_id = ctx["tenant_id"]
    row = check_hash_for_execution(
        db,
        approval_id,
        args_now,
        tenant_id=tenant_id,
        expected_hash=expected_hash,
    )
    if row.tool_name in Gw.PROHIBITED or row.tool_name not in Gw.REGISTRY:
        audit_svc.emit(
            tenant_id,
            corr,
            ctx["actor_type"],
            ctx["actor_id"],
            "approval.execution_blocked",
            "approval",
            approval_id,
            "approval-svc",
            conversation_id=row.conversation_id,
            approval_id=approval_id,
            result="DENY",
            error_code="E_PROHIBITED",
        )
        raise AppError("E_PROHIBITED", f"tool {row.tool_name} prohibited/unknown", customer_message_id="TOOL.PROHIBITED")

    now = datetime.now(timezone.utc)
    try:
        res = _dispatch_approved_tool(row.tool_name, args_now, corr)
    except AppError as exc:
        row.execution_status = "FAILED"
        row.executed_by = ctx["actor_id"]
        row.executed_at = now
        row.execution_error = exc.message
        row.execution_correlation_id = corr
        db.commit()
        Gw.record_call(row.conversation_id, row.tool_name, args_now, "FAILED", corr, approval_id, err=exc.error_code)
        audit_svc.emit(
            tenant_id,
            corr,
            ctx["actor_type"],
            ctx["actor_id"],
            "approval.execution_failed",
            "approval",
            approval_id,
            "approval-svc",
            conversation_id=row.conversation_id,
            approval_id=approval_id,
            result="FAILED",
            error_code=exc.error_code,
            after={"execution_status": "FAILED", "error": exc.message},
        )
        raise
    except Exception as exc:
        row.execution_status = "FAILED"
        row.executed_by = ctx["actor_id"]
        row.executed_at = now
        row.execution_error = str(exc)
        row.execution_correlation_id = corr
        db.commit()
        Gw.record_call(row.conversation_id, row.tool_name, args_now, "FAILED", corr, approval_id, err="E_UPSTREAM")
        audit_svc.emit(
            tenant_id,
            corr,
            ctx["actor_type"],
            ctx["actor_id"],
            "approval.execution_failed",
            "approval",
            approval_id,
            "approval-svc",
            conversation_id=row.conversation_id,
            approval_id=approval_id,
            result="FAILED",
            error_code="E_UPSTREAM",
            after={"execution_status": "FAILED", "error": str(exc)},
        )
        raise AppError("E_UPSTREAM", "approved tool execution failed", customer_message_id="APPROVAL.EXECUTION_FAILED") from exc

    row.execution_status = "EXECUTED"
    row.executed_by = ctx["actor_id"]
    row.executed_at = now
    row.execution_result = res
    row.execution_error = None
    row.execution_correlation_id = corr
    db.commit()
    Gw.record_call(row.conversation_id, row.tool_name, args_now, "SUCCESS", corr, approval_id)
    audit_svc.emit(
        tenant_id,
        corr,
        ctx["actor_type"],
        ctx["actor_id"],
        "approval.executed",
        "approval",
        approval_id,
        "approval-svc",
        conversation_id=row.conversation_id,
        approval_id=approval_id,
        result="OK",
        after={
            "execution_status": "EXECUTED",
            "tool_name": row.tool_name,
            "arguments_hash": row.arguments_hash,
        },
    )
    return _as_dict(row, now=now, audit_events=audit_svc.for_object("approval", approval_id, tenant_id))
