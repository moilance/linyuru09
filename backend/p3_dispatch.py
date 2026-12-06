"""Database outbox and broker dispatch for analysis jobs."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from .p1.db import AnalysisJob, JobOutbox, new_id, now_iso, record_audit_event
from .p3_celery import celery_available, dispatch_task


def _after(seconds: int) -> str:
    from datetime import datetime, timezone

    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


def enqueue_job(session: Session, job: AnalysisJob) -> JobOutbox:
    existing = session.scalar(select(JobOutbox).where(JobOutbox.job_id == job.id))
    if existing is not None:
        return existing
    outbox = JobOutbox(
        id=new_id("outbox"), job_id=job.id, task_name="aqua_research.execute_analysis_job",
        status="PENDING", attempts=0, next_attempt_at=now_iso(), created_at=now_iso(),
    )
    session.add(outbox)
    session.flush()
    return outbox


def dispatch_pending_once(session: Session, *, limit: int = 20, job_id: str | None = None, queue: str = "aqua-research") -> dict[str, Any]:
    now = now_iso()
    eligible = or_(
        JobOutbox.status == "PENDING",
        and_(JobOutbox.status == "DISPATCHING", JobOutbox.next_attempt_at <= now),
    )
    query = select(JobOutbox).where(eligible).order_by(JobOutbox.created_at).limit(limit)
    if job_id:
        query = select(JobOutbox).where(eligible, JobOutbox.job_id == job_id).limit(limit)
    rows = list(session.scalars(query))
    summary = {"inspected": len(rows), "dispatched": 0, "pending": 0, "failed_attempts": 0, "celery_available": celery_available(), "queue": queue}
    for outbox in rows:
        claimed = session.execute(
            update(JobOutbox)
            .where(JobOutbox.id == outbox.id, eligible)
            .values(status="DISPATCHING", attempts=JobOutbox.attempts + 1, next_attempt_at=_after(30))
        )
        if claimed.rowcount != 1:
            session.rollback()
            continue
        session.commit()
        outbox = session.get(JobOutbox, outbox.id)
        if outbox is None:
            continue
        try:
            if not celery_available():
                raise RuntimeError("Celery 套件或 broker 尚未可用。")
            dispatch_task(outbox.job_id, task_id=outbox.id, queue=queue)
            outbox.status = "DISPATCHED"
            outbox.dispatched_at = now_iso()
            outbox.last_error = None
            job = session.get(AnalysisJob, outbox.job_id)
            if job is not None:
                record_audit_event(
                    session, project_id=job.project_id, actor_id="scheduler", actor_role="scheduler",
                    action="ANALYSIS_JOB_DISPATCHED", resource_type="analysis_job", resource_id=job.id,
                    metadata={"outbox_id": outbox.id, "queue": queue, "attempt": outbox.attempts},
                )
            summary["dispatched"] += 1
        except Exception as exc:
            outbox.status = "PENDING"
            outbox.last_error = str(exc)[:2000]
            outbox.next_attempt_at = _after(min(300, 2 ** min(outbox.attempts, 8)))
            job = session.get(AnalysisJob, outbox.job_id)
            if job is not None:
                record_audit_event(
                    session, project_id=job.project_id, actor_id="scheduler", actor_role="scheduler",
                    action="ANALYSIS_JOB_DISPATCH_FAILED", resource_type="analysis_job", resource_id=job.id,
                    reason=str(exc)[:2000], metadata={"outbox_id": outbox.id, "queue": queue, "attempt": outbox.attempts},
                )
            summary["pending"] += 1
            summary["failed_attempts"] += 1
        session.commit()
    return summary
