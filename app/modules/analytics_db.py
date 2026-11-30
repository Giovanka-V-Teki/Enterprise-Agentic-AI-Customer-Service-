"""Unit 13 / FR-ANA DB-backed Management Metrics & Reporting.

All metrics are derived strictly from persisted tenant-scoped rows with explicit
definitions, denominators, time windows, and persisted source tables.
"""
from __future__ import annotations

import csv
import datetime
import io
from typing import Any

from sqlalchemy.orm import Session

from .models import CaseRow, HandoffRow, QaReviewRow, SlaRecordRow, TicketRow
from .models_a import ConversationRow

METRICS = {
    "cases_total": ("count(case_tbl)", "case_tbl"),
    "tickets_total": ("count(ticket)", "ticket"),
    "sla_attainment": ("1 - (sla_breached / sla_started)", "sla_record"),
    "reopen_rate": ("cases_reopened / closed_cases", "case_tbl"),
    "handoff_complete_rate": ("handoff_package_complete / handoff_total", "handoff"),
    "ai_containment_rate": ("conversations_without_handoff / conversations_total", "conversation+handoff"),
    "avg_qa_total": ("mean(qa_review.total)", "qa_review JOIN case_tbl"),
}


def _parse_iso(val: str | None) -> datetime.datetime | None:
    if not val:
        return None
    text = val.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt


def resolve_window(
    days: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    now = datetime.datetime.now(datetime.timezone.utc)
    start = _parse_iso(date_from)
    end = _parse_iso(date_to)
    if start is None and days is not None and days > 0:
        start = now - datetime.timedelta(days=days)
    if end is None and (start is not None or days is not None):
        end = now
    label = f"last_{days}d" if (days and not date_from and not date_to) else ("custom" if (start or end) else "all_time")
    return {
        "label": label,
        "days": days if (days and days > 0) else None,
        "date_from": start.isoformat(timespec="seconds") if start else None,
        "date_to": end.isoformat(timespec="seconds") if end else None,
        "_start": start,
        "_end": end,
    }


def _apply_window(query, column, window: dict[str, Any] | None):
    if not window:
        return query
    start = window.get("_start")
    end = window.get("_end")
    if start is not None:
        query = query.filter(column >= start)
    if end is not None:
        query = query.filter(column <= end)
    return query


def _public_window(window: dict[str, Any] | None) -> dict[str, Any]:
    w = window or resolve_window()
    return {
        "label": w["label"],
        "days": w["days"],
        "date_from": w["date_from"],
        "date_to": w["date_to"],
    }


def operational(db: Session, tenant_id: str = "TNT-TEST", window: dict[str, Any] | None = None) -> dict:
    cases_q = _apply_window(db.query(CaseRow).filter_by(tenant_id=tenant_id), CaseRow.logged_at, window)
    tickets_q = _apply_window(db.query(TicketRow).filter_by(tenant_id=tenant_id), TicketRow.created_at, window)
    sla_q = _apply_window(db.query(SlaRecordRow).filter_by(tenant_id=tenant_id), SlaRecordRow.started_at, window)

    cases = cases_q.count()
    tickets = tickets_q.count()
    open_cases = cases_q.filter(~CaseRow.status.in_(["CLOSED"])).count()
    sla_started = sla_q.count()
    breached = sla_q.filter(SlaRecordRow.state == "BREACHED").count()
    at_risk = sla_q.filter(SlaRecordRow.state == "AT_RISK").count()
    attainment = round(1 - breached / sla_started, 3) if sla_started > 0 else None

    return {
        "cases_total": cases,
        "tickets_total": tickets,
        "open_cases": open_cases,
        "sla_started": sla_started,
        "sla_at_risk": at_risk,
        "sla_breached": breached,
        "sla_attainment_ratio": attainment,
        "window": _public_window(window),
        "definitions": {
            "sla_attainment_ratio": METRICS["sla_attainment"][0],
            "denominator": sla_started,
            "source": METRICS["sla_attainment"][1],
        },
    }


def conversations_summary(db: Session, tenant_id: str = "TNT-TEST", window: dict[str, Any] | None = None) -> dict:
    convs = _apply_window(
        db.query(ConversationRow).filter_by(tenant_id=tenant_id),
        ConversationRow.created_at,
        window,
    ).all()
    total = len(convs)
    conv_ids = [c.conversation_id for c in convs]

    handed_off_ids: set[str] = set()
    if conv_ids:
        ho_rows = (
            db.query(HandoffRow.conversation_id)
            .filter(HandoffRow.tenant_id == tenant_id, HandoffRow.conversation_id.in_(conv_ids))
            .distinct()
            .all()
        )
        handed_off_ids = {r[0] for r in ho_rows if r[0]}

    handed_off_count = len(handed_off_ids)
    ai_contained_count = max(0, total - handed_off_count)
    ai_containment_rate = round(ai_contained_count / total, 3) if total > 0 else None

    by_channel: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for c in convs:
        ch = c.origin_channel or "UNKNOWN"
        by_channel[ch] = by_channel.get(ch, 0) + 1
        st = c.status or "UNKNOWN"
        by_status[st] = by_status.get(st, 0) + 1

    return {
        "total": total,
        "ai_contained": ai_contained_count,
        "handed_off": handed_off_count,
        "ai_containment_rate": ai_containment_rate,
        "by_channel": by_channel,
        "by_status": by_status,
        "window": _public_window(window),
        "definitions": {
            "ai_containment_rate": METRICS["ai_containment_rate"][0],
            "denominator": total,
            "source": METRICS["ai_containment_rate"][1],
        },
    }


def resolution(db: Session, tenant_id: str = "TNT-TEST", window: dict[str, Any] | None = None) -> dict:
    cases = _apply_window(
        db.query(CaseRow).filter_by(tenant_id=tenant_id),
        CaseRow.logged_at,
        window,
    ).all()
    closed = sum(1 for c in cases if c.status == "CLOSED")
    reopened = sum(1 for c in cases if (c.reopen_count or 0) > 0)
    reopen_rate = round(reopened / closed, 3) if closed > 0 else None
    return {
        "closed": closed,
        "reopen_count": reopened,
        "reopen_rate": reopen_rate,
        "target_SM13": "<=0.10",
        "window": _public_window(window),
        "definitions": {
            "reopen_rate": METRICS["reopen_rate"][0],
            "denominator": closed,
            "source": METRICS["reopen_rate"][1],
        },
    }


def handoff_stats(db: Session, tenant_id: str = "TNT-TEST", window: dict[str, Any] | None = None) -> dict:
    rows = _apply_window(
        db.query(HandoffRow).filter_by(tenant_id=tenant_id),
        HandoffRow.queued_at,
        window,
    ).all()
    by_reason: dict[str, int] = {}
    by_state: dict[str, int] = {}
    for r in rows:
        by_reason[r.reason_code] = by_reason.get(r.reason_code, 0) + 1
        by_state[r.state] = by_state.get(r.state, 0) + 1
    complete = sum(1 for r in rows if r.package_complete)
    complete_rate = round(complete / len(rows), 3) if rows else None
    return {
        "total": len(rows),
        "complete_count": complete,
        "by_reason": by_reason,
        "by_state": by_state,
        "complete_rate": complete_rate,
        "target_SM07": 1.0,
        "window": _public_window(window),
        "definitions": {
            "complete_rate": METRICS["handoff_complete_rate"][0],
            "denominator": len(rows),
            "source": METRICS["handoff_complete_rate"][1],
        },
    }


def driver_tree(db: Session, tenant_id: str = "TNT-TEST", window: dict[str, Any] | None = None) -> dict:
    tree: dict[str, dict[str, int]] = {}
    cases = _apply_window(
        db.query(CaseRow).filter_by(tenant_id=tenant_id),
        CaseRow.logged_at,
        window,
    ).all()
    for c in cases:
        cat = c.category or "UNCATEGORIZED"
        sub = c.sub_category or "-"
        tree.setdefault(cat, {}).setdefault(sub, 0)
        tree[cat][sub] += 1
    return tree


def qa_summary_windowed(db: Session, tenant_id: str = "TNT-TEST", window: dict[str, Any] | None = None) -> dict:
    q = (
        db.query(QaReviewRow)
        .join(CaseRow, QaReviewRow.item_id == CaseRow.case_id)
        .filter(CaseRow.tenant_id == tenant_id)
    )
    q = _apply_window(q, QaReviewRow.created_at, window)
    rows = q.all()
    n = len(rows)
    avg_total = round(sum(r.total for r in rows) / n, 2) if n > 0 else None
    auto_fails = sum(1 for r in rows if r.auto_fail)
    return {
        "n": n,
        "avg_total": avg_total,
        "max_total": 80,
        "auto_fail_count": auto_fails,
        "auto_fail_rate": round(auto_fails / n, 3) if n > 0 else None,
        "window": _public_window(window),
        "definitions": {
            "avg_total": METRICS["avg_qa_total"][0],
            "denominator": n,
            "source": METRICS["avg_qa_total"][1],
        },
    }


def overview(
    db: Session,
    tenant_id: str = "TNT-TEST",
    days: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict:
    window = resolve_window(days=days, date_from=date_from, date_to=date_to)
    op = operational(db, tenant_id, window)
    convs = conversations_summary(db, tenant_id, window)
    res = resolution(db, tenant_id, window)
    ho = handoff_stats(db, tenant_id, window)
    tree = driver_tree(db, tenant_id, window)
    qa = qa_summary_windowed(db, tenant_id, window)
    pub_win = _public_window(window)

    metric_definitions = [
        {
            "metric": "sla_attainment_ratio",
            "label": "Ketercapaian SLA",
            "formula": METRICS["sla_attainment"][0],
            "denominator": op["sla_started"],
            "source": METRICS["sla_attainment"][1],
            "time_range": pub_win["label"],
        },
        {
            "metric": "ai_containment_rate",
            "label": "Rasio Penanganan Mandiri AI",
            "formula": METRICS["ai_containment_rate"][0],
            "denominator": convs["total"],
            "source": METRICS["ai_containment_rate"][1],
            "time_range": pub_win["label"],
        },
        {
            "metric": "reopen_rate",
            "label": "Rasio Kasus Dibuka Ulang",
            "formula": METRICS["reopen_rate"][0],
            "denominator": res["closed"],
            "source": METRICS["reopen_rate"][1],
            "time_range": pub_win["label"],
        },
        {
            "metric": "handoff_complete_rate",
            "label": "Kelengkapan Paket Handoff",
            "formula": METRICS["handoff_complete_rate"][0],
            "denominator": ho["total"],
            "source": METRICS["handoff_complete_rate"][1],
            "time_range": pub_win["label"],
        },
        {
            "metric": "avg_qa_total",
            "label": "Rata-rata Skor QA",
            "formula": METRICS["avg_qa_total"][0],
            "denominator": qa["n"],
            "source": METRICS["avg_qa_total"][1],
            "time_range": pub_win["label"],
        },
    ]

    return {
        "tenant_id": tenant_id,
        "window": pub_win,
        "operational": op,
        "conversations": convs,
        "resolution": res,
        "handoff": ho,
        "driver_tree": tree,
        "qa": qa,
        "metric_definitions": metric_definitions,
    }


def export_rows(
    db: Session,
    tenant_id: str,
    kind: str = "cases",
    days: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> list[dict]:
    window = resolve_window(days=days, date_from=date_from, date_to=date_to)
    if kind == "cases":
        rows = _apply_window(db.query(CaseRow).filter_by(tenant_id=tenant_id), CaseRow.logged_at, window).all()
        return [
            {
                "case_id": c.case_id,
                "status": c.status,
                "category": c.category,
                "sub_category": c.sub_category or "",
                "severity": c.severity_confirmed or c.severity_proposed,
                "reopen_count": c.reopen_count,
                "logged_at": c.logged_at.isoformat(timespec="seconds") if c.logged_at else "",
            }
            for c in rows
        ]
    if kind == "handoffs":
        rows = _apply_window(db.query(HandoffRow).filter_by(tenant_id=tenant_id), HandoffRow.queued_at, window).all()
        return [
            {
                "handoff_id": h.handoff_id,
                "conversation_id": h.conversation_id,
                "reason": h.reason_code,
                "priority": h.priority_score,
                "state": h.state,
                "package_complete": h.package_complete,
                "queued_at": h.queued_at.isoformat(timespec="seconds") if h.queued_at else "",
            }
            for h in rows
        ]
    if kind == "conversations":
        rows = _apply_window(db.query(ConversationRow).filter_by(tenant_id=tenant_id), ConversationRow.created_at, window).all()
        return [
            {
                "conversation_id": c.conversation_id,
                "origin_channel": c.origin_channel,
                "status": c.status,
                "intent_current": c.intent_current or "",
                "reopen_count": c.reopen_count,
                "created_at": c.created_at.isoformat(timespec="seconds") if c.created_at else "",
            }
            for c in rows
        ]
    if kind == "summary":
        ov = overview(db, tenant_id, days=days, date_from=date_from, date_to=date_to)
        return [
            {
                "metric": d["metric"],
                "label": d["label"],
                "denominator": d["denominator"],
                "formula": d["formula"],
                "source": d["source"],
                "time_range": d["time_range"],
            }
            for d in ov["metric_definitions"]
        ]
    return []


def to_csv(rows: list[dict]) -> str:
    if not rows:
        return ""
    cols = list(rows[0].keys())
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=cols, extrasaction="ignore", lineterminator="\r\n")
    writer.writeheader()
    for row in rows:
        safe = {}
        for key in cols:
            value = row.get(key, "")
            text = "" if value is None else str(value)
            if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
                text = "'" + text
            safe[key] = text
        writer.writerow(safe)
    return stream.getvalue()
