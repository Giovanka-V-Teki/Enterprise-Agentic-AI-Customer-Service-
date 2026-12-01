"""Unit 15 — Observable, durable background worker runner for SLA & Outbox jobs.

Can be invoked programmatically via API (`/internal/workers/run`) or run as a
standalone background worker process:
    python -m app.modules.worker_runner --once
    python -m app.modules.worker_runner --loop --interval 60
"""
from __future__ import annotations

import argparse
import datetime
import os
import time
from typing import Any

from sqlalchemy.orm import Session

from ..core.db import SessionLocal
from ..core.ids import new_id
from . import outbox as Outbox
from . import sla_tick as SlaTick
from .models import WorkerRunRow


def _record_run(
    db: Session,
    *,
    tenant_id: str,
    worker_name: str,
    corr: str,
    fn,
) -> dict[str, Any]:
    started = datetime.datetime.now(datetime.timezone.utc)
    run_id = new_id("turn").replace("TRN-", "WRK-", 1)
    status = "OK"
    summary: dict[str, Any] = {}
    err_msg: str | None = None
    try:
        summary = fn()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        status = "FAILED"
        err_msg = str(exc)[:500]
    finished = datetime.datetime.now(datetime.timezone.utc)
    row = WorkerRunRow(
        run_id=run_id,
        tenant_id=tenant_id,
        worker_name=worker_name,
        status=status,
        correlation_id=corr,
        summary=summary,
        error_message=err_msg,
        started_at=started,
        finished_at=finished,
    )
    db.add(row)
    db.commit()
    return _serialize(row)


def _serialize(row: WorkerRunRow) -> dict[str, Any]:
    return {
        "run_id": row.run_id,
        "tenant_id": row.tenant_id,
        "worker_name": row.worker_name,
        "status": row.status,
        "correlation_id": row.correlation_id,
        "summary": row.summary or {},
        "error_message": row.error_message,
        "started_at": row.started_at.isoformat(timespec="seconds") if row.started_at else None,
        "finished_at": row.finished_at.isoformat(timespec="seconds") if row.finished_at else None,
    }


def run_sla_cycle(db: Session, tenant_id: str = "TNT-TEST", corr: str = "COR-WORKER-SLA") -> dict[str, Any]:
    return _record_run(
        db,
        tenant_id=tenant_id,
        worker_name="sla_tick",
        corr=corr,
        fn=lambda: SlaTick.tick(db, corr=corr),
    )


def run_outbox_cycle(db: Session, tenant_id: str = "TNT-TEST", corr: str = "COR-WORKER-OUTBOX") -> dict[str, Any]:
    return _record_run(
        db,
        tenant_id=tenant_id,
        worker_name="outbox_drain",
        corr=corr,
        fn=lambda: Outbox.drain(db, corr=corr, tenant_id=tenant_id),
    )


def run_all_cycles(db: Session, tenant_id: str = "TNT-TEST", corr: str = "COR-WORKER-ALL") -> dict[str, Any]:
    sla_run = run_sla_cycle(db, tenant_id=tenant_id, corr=corr)
    outbox_run = run_outbox_cycle(db, tenant_id=tenant_id, corr=corr)
    return {"sla_tick": sla_run, "outbox_drain": outbox_run}


def get_worker_status(db: Session, tenant_id: str = "TNT-TEST", limit: int = 20) -> dict[str, Any]:
    capped = max(1, min(int(limit or 20), 100))
    runs = (
        db.query(WorkerRunRow)
        .filter_by(tenant_id=tenant_id)
        .order_by(WorkerRunRow.started_at.desc())
        .limit(capped)
        .all()
    )
    outbox_stats = Outbox.status_summary(db, tenant_id)
    return {
        "tenant_id": tenant_id,
        "outbox": outbox_stats,
        "recent_runs": [_serialize(r) for r in runs],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="EAICS Durable Background Worker Runner")
    parser.add_argument("--once", action="store_true", help="Run one SLA + outbox cycle and exit")
    parser.add_argument("--loop", action="store_true", help="Run continuously at --interval seconds")
    parser.add_argument("--interval", type=int, default=60, help="Loop interval in seconds (default: 60)")
    parser.add_argument("--tenant", type=str, default=os.getenv("DEV_TENANT_ID", "TNT-TEST"), help="Tenant ID")
    args = parser.parse_args()

    def _cycle():
        db = SessionLocal()
        try:
            res = run_all_cycles(db, tenant_id=args.tenant)
            print(
                f"[worker_runner] tenant={args.tenant} sla={res['sla_tick']['status']} "
                f"outbox={res['outbox_drain']['status']}",
                flush=True,
            )
        finally:
            db.close()

    if args.loop and not args.once:
        while True:
            _cycle()
            time.sleep(max(5, args.interval))
    else:
        _cycle()


if __name__ == "__main__":
    main()
