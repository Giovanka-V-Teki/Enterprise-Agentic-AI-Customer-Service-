"""FR-QA-001..007 DB-backed: sampling ber-seed, bukti percakapan sumber, skor, auto-fail, temuan, & metrik."""
from __future__ import annotations

import random
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from ..core import audit as audit_svc
from ..core.errors import AppError
from ..core.ids import new_id
from .models import CaseRow, HandoffRow, QaFindingRow, QaReviewRow, QaSampleRow
from .models_a import ConversationRow, IntentRow, MessageRow, ToolCallRow

AUTO_FAIL_RULES = ["PII_UNDER_AL", "NO_CITATION", "PROHIBITED_TOOL"]
SCORE_FIELDS = ["identitas", "sitasi", "klasifikasi", "tool", "bukti", "komunikasi", "komitmen", "penutupan"]
FINDING_TYPES = ("individual_coaching", "knowledge_gap", "process_defect", "ai_defect", "system_defect")
FINDING_STATUSES = ("OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED")
SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
MAX_SCORE_TOTAL = len(SCORE_FIELDS) * 10

_QA_MIGRATION_COLUMNS = {
    "qa_sample": {
        "tenant_id": "VARCHAR(30) DEFAULT 'TNT-TEST'",
    },
    "qa_review": {
        "conversation_id": "VARCHAR(30)",
        "status": "VARCHAR(20) DEFAULT 'COMPLETED'",
        "evidence_refs": "JSON",
        "notes": "TEXT DEFAULT ''",
    },
    "qa_finding": {
        "conversation_id": "VARCHAR(30)",
        "evidence_refs": "JSON",
        "resolution_note": "TEXT DEFAULT ''",
    },
}


def ensure_qa_provenance_columns(bind_engine) -> None:
    """Safely add Unit 12 provenance columns to pre-existing QA tables."""
    inspector = inspect(bind_engine)
    with bind_engine.begin() as conn:
        for table_name, cols in _QA_MIGRATION_COLUMNS.items():
            if not inspector.has_table(table_name):
                continue
            existing = {c["name"] for c in inspector.get_columns(table_name)}
            for col_name, col_ddl in cols.items():
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}"))


def _route_for_finding(ftype: str) -> str:
    if ftype == "knowledge_gap":
        return "knowledge-manager"
    if ftype in ("process_defect", "system_defect", "ai_defect"):
        return "root-cause-register"
    return "agent-coach"


def _validate_evidence_refs(db: Session, conversation_id: str | None, evidence_refs: dict | None) -> dict:
    if evidence_refs is None:
        return {}
    if not isinstance(evidence_refs, dict):
        raise AppError("E_VALIDATION", "evidence_refs must be a JSON object", customer_message_id="QA.EVIDENCE_INVALID")
    msg_ids = evidence_refs.get("message_ids") or []
    tool_ids = evidence_refs.get("tool_call_ids") or []
    note = str(evidence_refs.get("notes") or "").strip()
    if not isinstance(msg_ids, list) or not isinstance(tool_ids, list):
        raise AppError("E_VALIDATION", "message_ids and tool_call_ids must be lists", customer_message_id="QA.EVIDENCE_INVALID")
    clean_msgs = [str(m).strip() for m in msg_ids if str(m).strip()]
    clean_tools = [str(t).strip() for t in tool_ids if str(t).strip()]
    if clean_msgs:
        if not conversation_id:
            raise AppError("E_VALIDATION", "case has no linked source conversation for cited messages",
                           customer_message_id="QA.EVIDENCE_INVALID")
        valid_msgs = {
            r[0] for r in db.query(MessageRow.message_id).filter_by(conversation_id=conversation_id).all()
        }
        invalid = [m for m in clean_msgs if m not in valid_msgs]
        if invalid:
            raise AppError("E_VALIDATION", f"cited message_ids not found in source conversation: {invalid}",
                           customer_message_id="QA.EVIDENCE_INVALID")
    if clean_tools:
        if not conversation_id:
            raise AppError("E_VALIDATION", "case has no linked source conversation for cited tool_calls",
                           customer_message_id="QA.EVIDENCE_INVALID")
        valid_tools = {
            r[0] for r in db.query(ToolCallRow.tool_call_id).filter_by(conversation_id=conversation_id).all()
        }
        invalid_t = [t for t in clean_tools if t not in valid_tools]
        if invalid_t:
            raise AppError("E_VALIDATION", f"cited tool_call_ids not found in source conversation: {invalid_t}",
                           customer_message_id="QA.EVIDENCE_INVALID")
    return {"message_ids": clean_msgs, "tool_call_ids": clean_tools, "notes": note}


def list_qa_queue_db(db: Session, tenant_id: str = "TNT-TEST") -> list[dict]:
    """List tenant cases eligible for QA review with risk flags and existing review counts."""
    cases = (db.query(CaseRow).filter_by(tenant_id=tenant_id)
             .order_by(CaseRow.logged_at.desc()).limit(100).all())
    reviews = (db.query(QaReviewRow).join(CaseRow, QaReviewRow.item_id == CaseRow.case_id)
               .filter(CaseRow.tenant_id == tenant_id).order_by(QaReviewRow.created_at.desc()).all())
    revs_by_case: dict[str, list[QaReviewRow]] = {}
    for r in reviews:
        revs_by_case.setdefault(r.item_id, []).append(r)

    items = []
    for c in cases:
        c_revs = revs_by_case.get(c.case_id, [])
        is_mandatory = bool((c.reopen_count or 0) > 0 or (c.severity_confirmed in ("HIGH", "CRITICAL")) or (c.severity_proposed in ("HIGH", "CRITICAL")))
        eligible = bool(c.status in ("CLOSED", "RESOLVED", "REOPENED") or is_mandatory)
        latest = c_revs[0] if c_revs else None
        items.append({
            "case_id": c.case_id,
            "customer_reference": c.customer_reference,
            "conversation_id": c.origin_conversation_id,
            "category": c.category,
            "severity": c.severity_confirmed or c.severity_proposed,
            "status": c.status,
            "reopen_count": c.reopen_count or 0,
            "mandatory_risk": is_mandatory,
            "eligible": eligible,
            "review_count": len(c_revs),
            "latest_review_id": latest.review_id if latest else None,
            "latest_review_status": (latest.status or ("AUTO_FAILED" if latest.auto_fail else "COMPLETED")) if latest else "UNREVIEWED",
            "latest_score": latest.total if latest else None,
            "logged_at": c.logged_at.isoformat() if c.logged_at else None,
        })
    return items


def get_item_evidence_db(db: Session, case_id: str, tenant_id: str = "TNT-TEST") -> dict:
    """Return read-only source conversation evidence bundle for a tenant case."""
    case = db.query(CaseRow).filter_by(case_id=case_id, tenant_id=tenant_id).first()
    if not case:
        raise AppError("E_NOT_FOUND", "case not found", customer_message_id="CASE.NOT_FOUND")
    conv_id = case.origin_conversation_id
    conv = db.query(ConversationRow).filter_by(conversation_id=conv_id, tenant_id=tenant_id).first() if conv_id else None
    messages = (
        db.query(MessageRow).filter_by(conversation_id=conv_id)
        .order_by(MessageRow.sequence_no.asc(), MessageRow.occurred_at.asc()).all()
        if conv else []
    )
    tool_calls = (
        db.query(ToolCallRow).filter_by(conversation_id=conv_id)
        .order_by(ToolCallRow.called_at.asc()).all()
        if conv else []
    )
    intents = (
        db.query(IntentRow).filter_by(conversation_id=conv_id)
        .order_by(IntentRow.classified_at.asc()).all()
        if conv else []
    )
    handoff = (
        db.query(HandoffRow).filter_by(conversation_id=conv_id, tenant_id=tenant_id)
        .order_by(HandoffRow.queued_at.desc()).first()
        if conv else None
    )
    reviews = (
        db.query(QaReviewRow).filter_by(item_id=case_id)
        .order_by(QaReviewRow.created_at.desc()).all()
    )
    return {
        "case": {
            "case_id": case.case_id,
            "customer_reference": case.customer_reference,
            "conversation_id": conv_id,
            "category": case.category,
            "severity": case.severity_confirmed or case.severity_proposed,
            "status": case.status,
            "reopen_count": case.reopen_count or 0,
            "logged_at": case.logged_at.isoformat() if case.logged_at else None,
        },
        "conversation": {
            "conversation_id": conv.conversation_id,
            "status": conv.status,
            "language": conv.language,
            "intent_current": conv.intent_current,
            "vulnerability_flag": conv.vulnerability_flag,
            "safety_flag": conv.safety_flag,
        } if conv else None,
        "messages": [
            {
                "message_id": m.message_id,
                "sequence_no": m.sequence_no,
                "direction": m.direction,
                "author_type": m.author_type,
                "author_id": m.author_id,
                "content": m.content,
                "citations": m.citations or [],
                "occurred_at": m.occurred_at.isoformat() if m.occurred_at else None,
            }
            for m in messages
        ],
        "tool_calls": [
            {
                "tool_call_id": t.tool_call_id,
                "tool_name": t.tool_name,
                "status": t.status,
                "error_code": t.error_code,
                "called_at": t.called_at.isoformat() if t.called_at else None,
            }
            for t in tool_calls
        ],
        "intents": [
            {
                "intent_code": i.intent_code,
                "confidence": i.confidence,
                "decision": i.decision,
                "classified_at": i.classified_at.isoformat() if i.classified_at else None,
            }
            for i in intents
        ],
        "handoff": {
            "handoff_id": handoff.handoff_id,
            "reason_code": handoff.reason_code,
            "state": handoff.state,
            "accepted_by": handoff.accepted_by,
        } if handoff else None,
        "existing_reviews": [
            {
                "review_id": r.review_id,
                "status": r.status or ("AUTO_FAILED" if r.auto_fail else "COMPLETED"),
                "total": r.total,
                "auto_fail": r.auto_fail,
                "auto_fail_criterion": r.auto_fail_criterion,
                "reviewer_id": r.reviewer_id,
                "evidence_refs": r.evidence_refs or {},
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in reviews
        ],
    }


def draw_sample_db(db: Session, seed: int = 42, corr: str = "COR-QA", tenant_id: str = "TNT-TEST",
                   actor_id: str = "qa-sampler", actor_type: str = "SYSTEM") -> dict:
    # populasi: case CLOSED/RESOLVED/REOPENED + mandatory: reopened/escalated/high
    all_cases = db.query(CaseRow).filter_by(tenant_id=tenant_id).all()
    closed_ids = [c.case_id for c in all_cases if c.status in ("CLOSED", "RESOLVED", "REOPENED")]
    mandatory = [
        c.case_id for c in all_cases
        if (c.reopen_count or 0) > 0 or (c.severity_confirmed in ("HIGH", "CRITICAL"))
    ]
    rnd = random.Random(seed)
    base = set(rnd.sample(closed_ids, max(0, int(len(closed_ids) * 0.1)))) if closed_ids else set()
    selected = sorted(base | set(mandatory))
    run_id = new_id("qa_review")
    db.add(QaSampleRow(sample_run_id=run_id, tenant_id=tenant_id, seed=seed, selected=selected))
    db.commit()
    audit_svc.emit(tenant_id, corr, actor_type, actor_id, "qa.sample_drawn",
                   "qa_sample", run_id, "qa-svc",
                   after={"selected": selected, "seed": seed, "population_size": len(closed_ids),
                          "mandatory_count": len(mandatory)})
    return {
        "sample_run_id": run_id,
        "method": "10pct_random+100pct_risk",
        "seed": seed,
        "selected_ids": selected,
        "population_size": len(closed_ids),
        "mandatory_count": len(mandatory),
        "selected_count": len(selected),
    }


def list_samples_db(db: Session, tenant_id: str = "TNT-TEST") -> list[dict]:
    rows = (db.query(QaSampleRow).filter_by(tenant_id=tenant_id)
            .order_by(QaSampleRow.created_at.desc()).limit(30).all())
    return [
        {
            "sample_run_id": r.sample_run_id,
            "method": r.method,
            "seed": r.seed,
            "selected_ids": r.selected or [],
            "selected_count": len(r.selected or []),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


def score_db(db: Session, item_id: str, scores: dict, reviewer: str, corr: str,
             auto_fail: str | None = None, tenant_id: str = "TNT-TEST",
             evidence_refs: dict | None = None, notes: str = "") -> dict:
    case = db.query(CaseRow).filter_by(case_id=item_id, tenant_id=tenant_id).first()
    if not case:
        raise AppError("E_NOT_FOUND", "case not found", customer_message_id="CASE.NOT_FOUND")
    if not isinstance(scores, dict):
        raise AppError("E_VALIDATION", "scores must be a JSON object", customer_message_id="QA.FIELD")
    if not auto_fail and not scores:
        raise AppError("E_VALIDATION", "scores required when auto_fail is not set", customer_message_id="QA.SCORES_REQUIRED")
    for k in scores:
        if k not in SCORE_FIELDS:
            raise AppError("E_VALIDATION", f"unknown score field {k}", customer_message_id="QA.FIELD")
    if auto_fail and auto_fail not in AUTO_FAIL_RULES:
        raise AppError("E_VALIDATION", "unknown auto-fail rule", customer_message_id="QA.AUTO_FAIL")
    clean_scores: dict[str, int] = {}
    for k, v in scores.items():
        iv = int(v)
        if not (0 <= iv <= 10):
            raise AppError("E_VALIDATION", f"score {k} out of range", customer_message_id="QA.RANGE")
        clean_scores[k] = iv

    conv_id = case.origin_conversation_id
    clean_evidence = _validate_evidence_refs(db, conv_id, evidence_refs)
    total = 0 if auto_fail else sum(clean_scores.values())
    status = "AUTO_FAILED" if auto_fail else "COMPLETED"
    rid = new_id("qa_review")
    row = QaReviewRow(
        review_id=rid,
        item_id=item_id,
        conversation_id=conv_id,
        reviewer_id=reviewer,
        status=status,
        scores=clean_scores,
        total=total,
        auto_fail=bool(auto_fail),
        auto_fail_criterion=auto_fail,
        evidence_refs=clean_evidence,
        notes=(notes or "").strip(),
    )
    db.add(row)
    db.commit()
    audit_svc.emit(tenant_id, corr, "HUMAN_AGENT", reviewer, "qa.review_completed",
                   "qa_review", rid, "qa-svc", conversation_id=conv_id,
                   after={"item_id": item_id, "total": total, "status": status,
                          "auto_fail": bool(auto_fail), "evidence_refs": clean_evidence})
    return {
        "review_id": rid,
        "item_id": item_id,
        "conversation_id": conv_id,
        "status": status,
        "scores": clean_scores,
        "total": total,
        "max_total": MAX_SCORE_TOTAL,
        "auto_fail": bool(auto_fail),
        "auto_fail_criterion": auto_fail,
        "reviewer_id": reviewer,
        "evidence_refs": clean_evidence,
        "notes": row.notes,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def list_reviews_db(db: Session, tenant_id: str = "TNT-TEST", status: str | None = None) -> list[dict]:
    rows = (
        db.query(QaReviewRow, CaseRow)
        .join(CaseRow, QaReviewRow.item_id == CaseRow.case_id)
        .filter(CaseRow.tenant_id == tenant_id)
        .order_by(QaReviewRow.created_at.desc())
        .limit(100)
        .all()
    )
    items = []
    for r, c in rows:
        eff_status = r.status or ("AUTO_FAILED" if r.auto_fail else "COMPLETED")
        if status and status.upper() != "ALL" and eff_status != status.upper():
            continue
        items.append({
            "review_id": r.review_id,
            "item_id": r.item_id,
            "customer_reference": c.customer_reference,
            "conversation_id": r.conversation_id or c.origin_conversation_id,
            "category": c.category,
            "reviewer_id": r.reviewer_id,
            "status": eff_status,
            "scores": r.scores or {},
            "total": r.total,
            "max_total": MAX_SCORE_TOTAL,
            "auto_fail": r.auto_fail,
            "auto_fail_criterion": r.auto_fail_criterion,
            "evidence_refs": r.evidence_refs or {},
            "notes": r.notes or "",
            "created_at": r.created_at.isoformat() if r.created_at else None,
        })
    return items


def add_finding_db(db: Session, review_id: str, ftype: str, severity: str,
                   description: str, corr: str, ctx: dict,
                   evidence_refs: dict | None = None) -> dict:
    if ftype not in FINDING_TYPES:
        raise AppError("E_VALIDATION", "unknown finding type", customer_message_id="QA.FINDING_TYPE")
    clean_sev = (severity or "MEDIUM").strip().upper()
    if clean_sev not in SEVERITIES:
        raise AppError("E_VALIDATION", "unknown finding severity", customer_message_id="QA.SEVERITY")
    clean_desc = (description or "").strip()
    if not clean_desc:
        raise AppError("E_VALIDATION", "finding description required", customer_message_id="QA.DESC_REQUIRED")

    tenant_id = ctx.get("tenant_id", "TNT-TEST")
    review = db.query(QaReviewRow).filter_by(review_id=review_id).first()
    case = db.query(CaseRow).filter_by(case_id=review.item_id, tenant_id=tenant_id).first() if review else None
    if not case:
        raise AppError("E_NOT_FOUND", "review not found", customer_message_id="QA.NOT_FOUND")

    conv_id = review.conversation_id or case.origin_conversation_id
    clean_evidence = _validate_evidence_refs(db, conv_id, evidence_refs if evidence_refs is not None else (review.evidence_refs or {}))
    fid = new_id("qa_review")
    row = QaFindingRow(
        finding_id=fid,
        review_id=review_id,
        conversation_id=conv_id,
        type=ftype,
        severity=clean_sev,
        description=clean_desc,
        evidence_refs=clean_evidence,
        resolution_note="",
        status="OPEN",
    )
    db.add(row)
    db.commit()
    audit_svc.emit(tenant_id, corr, ctx["actor_type"], ctx["actor_id"], "qa.finding_raised",
                   "qa_finding", fid, "qa-svc", conversation_id=conv_id, reason=ftype,
                   after={"review_id": review_id, "type": ftype, "severity": clean_sev, "status": "OPEN"})
    return {
        "finding_id": fid,
        "review_id": review_id,
        "item_id": review.item_id,
        "conversation_id": conv_id,
        "type": ftype,
        "severity": clean_sev,
        "description": clean_desc,
        "evidence_refs": clean_evidence,
        "routed_to": _route_for_finding(ftype),
        "status": "OPEN",
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def list_findings_db(db: Session, tenant_id: str = "TNT-TEST", status: str | None = None) -> list[dict]:
    rows = (
        db.query(QaFindingRow, QaReviewRow, CaseRow)
        .join(QaReviewRow, QaFindingRow.review_id == QaReviewRow.review_id)
        .join(CaseRow, QaReviewRow.item_id == CaseRow.case_id)
        .filter(CaseRow.tenant_id == tenant_id)
        .order_by(QaFindingRow.created_at.desc())
        .limit(100)
        .all()
    )
    items = []
    for f, r, c in rows:
        if status and status.upper() != "ALL" and f.status != status.upper():
            continue
        items.append({
            "finding_id": f.finding_id,
            "review_id": f.review_id,
            "item_id": r.item_id,
            "customer_reference": c.customer_reference,
            "conversation_id": f.conversation_id or r.conversation_id or c.origin_conversation_id,
            "type": f.type,
            "severity": f.severity,
            "description": f.description,
            "evidence_refs": f.evidence_refs or {},
            "resolution_note": f.resolution_note or "",
            "routed_to": _route_for_finding(f.type),
            "status": f.status,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        })
    return items


def update_finding_db(db: Session, finding_id: str, status: str, resolution_note: str,
                      corr: str, ctx: dict) -> dict:
    clean_status = (status or "").strip().upper()
    if clean_status not in FINDING_STATUSES:
        raise AppError("E_VALIDATION", f"status must be one of {FINDING_STATUSES}", customer_message_id="QA.FINDING_STATUS")
    tenant_id = ctx.get("tenant_id", "TNT-TEST")
    row = (
        db.query(QaFindingRow)
        .join(QaReviewRow, QaFindingRow.review_id == QaReviewRow.review_id)
        .join(CaseRow, QaReviewRow.item_id == CaseRow.case_id)
        .filter(QaFindingRow.finding_id == finding_id, CaseRow.tenant_id == tenant_id)
        .first()
    )
    if not row:
        raise AppError("E_NOT_FOUND", "finding not found", customer_message_id="QA.FINDING_NOT_FOUND")
    old_status = row.status
    row.status = clean_status
    if resolution_note is not None:
        row.resolution_note = str(resolution_note).strip()
    db.commit()
    audit_svc.emit(tenant_id, corr, ctx["actor_type"], ctx["actor_id"], "qa.finding_updated",
                   "qa_finding", finding_id, "qa-svc", conversation_id=row.conversation_id,
                   before={"status": old_status},
                   after={"status": clean_status, "resolution_note": row.resolution_note})
    return {
        "finding_id": row.finding_id,
        "review_id": row.review_id,
        "status": row.status,
        "resolution_note": row.resolution_note,
        "routed_to": _route_for_finding(row.type),
    }


def summary_db(db: Session, tenant_id: str = "TNT-TEST") -> dict:
    all_cases = db.query(CaseRow).filter_by(tenant_id=tenant_id).all()
    eligible_cases = sum(
        1 for c in all_cases
        if c.status in ("CLOSED", "RESOLVED", "REOPENED")
        or (c.reopen_count or 0) > 0
        or c.severity_confirmed in ("HIGH", "CRITICAL")
        or c.severity_proposed in ("HIGH", "CRITICAL")
    )
    revs = (
        db.query(QaReviewRow).join(CaseRow, QaReviewRow.item_id == CaseRow.case_id)
        .filter(CaseRow.tenant_id == tenant_id).all()
    )
    findings_open = (
        db.query(QaFindingRow)
        .join(QaReviewRow, QaFindingRow.review_id == QaReviewRow.review_id)
        .join(CaseRow, QaReviewRow.item_id == CaseRow.case_id)
        .filter(CaseRow.tenant_id == tenant_id, QaFindingRow.status.in_(("OPEN", "IN_PROGRESS")))
        .count()
    )
    reviewed_case_ids = {r.item_id for r in revs}
    coverage_ratio = round(len(reviewed_case_ids) / eligible_cases, 3) if eligible_cases else 0.0
    definitions = {
        "source": "qa_review JOIN case_tbl (tenant-scoped persisted rows)",
        "n": "count(qa_review) for tenant",
        "avg_total": "mean(qa_review.total) over denominator n (scale 0..80)",
        "auto_fail_rate": "count(qa_review.auto_fail = true) / n",
        "coverage_ratio": "count(distinct reviewed case_id) / eligible_cases",
        "eligible_cases": "cases with status IN (CLOSED, RESOLVED, REOPENED) OR reopen_count > 0 OR severity IN (HIGH, CRITICAL)",
    }
    if not revs:
        return {
            "n": 0,
            "avg_total": 0,
            "max_total": MAX_SCORE_TOTAL,
            "auto_fail_rate": 0,
            "eligible_cases": eligible_cases,
            "reviewed_cases": 0,
            "coverage_ratio": 0.0,
            "open_findings": findings_open,
            "by_field": {},
            "definitions": definitions,
        }
    avg = sum(r.total for r in revs) / len(revs)
    afr = sum(1 for r in revs if r.auto_fail) / len(revs)
    by_field: dict[str, float] = {}
    for f in SCORE_FIELDS:
        vals = [r.scores.get(f, 0) for r in revs if f in (r.scores or {})]
        by_field[f] = round(sum(vals) / len(vals), 2) if vals else 0
    return {
        "n": len(revs),
        "avg_total": round(avg, 2),
        "max_total": MAX_SCORE_TOTAL,
        "auto_fail_rate": round(afr, 3),
        "eligible_cases": eligible_cases,
        "reviewed_cases": len(reviewed_case_ids),
        "coverage_ratio": coverage_ratio,
        "open_findings": findings_open,
        "by_field": by_field,
        "definitions": definitions,
    }
