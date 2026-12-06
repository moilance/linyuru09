"""Database outbox and broker dispatch for analysis jobs."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from .p1.config import settings
from .p1.db import AnalysisJob, JobOutbox, create_notification, new_id, now_iso, record_audit_event
from .p3_celery import celery_available, dispatch_task
from .p35_reconciliation import ensure_dead_letter
from .p4_observability import observe_worker_event, refresh_job_health_metrics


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
    summary = {
        "inspected": len(rows), "dispatched": 0, "pending": 0, "failed_attempts": 0,
        "dead_lettered": 0, "celery_available": celery_available(), "queue": queue,
    }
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
            observe_worker_event("outbox_dispatched")
            job = session.get(AnalysisJob, outbox.job_id)
            if job is not None:
                record_audit_event(
                    session, project_id=job.project_id, actor_id="scheduler", actor_role="scheduler",
                    action="ANALYSIS_JOB_DISPATCHED", resource_type="analysis_job", resource_id=job.id,
                    metadata={"outbox_id": outbox.id, "queue": queue, "attempt": outbox.attempts},
                )
            summary["dispatched"] += 1
        except Exception as exc:
            message = str(exc)[:2000]
            outbox.last_error = message
            job = session.get(AnalysisJob, outbox.job_id)
            if outbox.attempts >= settings.max_dispatch_attempts:
                outbox.status = "FAILED_STALE"
                outbox.next_attempt_at = now_iso()
                observe_worker_event("outbox_dead_lettered")
                if job is not None:
                    job.status = "FAILED"
                    job.error_message = f"OUTBOX_DEAD_LETTER: {message}"[:4000]
                    job.result_json = {
                        "origin": "SYNTHETIC_ONLY", "scientific_release": False,
                        "prediction_release": False, "error": job.error_message,
                    }
                    ensure_dead_letter(
                        session, job, source="OUTBOX_DISPATCH", reason=message,
                        attempts=outbox.attempts,
                        payload={"outbox_id": outbox.id, "queue": queue, "status": outbox.status},
                    )
                    create_notification(
                        session, project_id=job.project_id, job_id=job.id, kind="JOB_FAILED",
                        title="研究工作投遞失敗",
                        message="背景工作未能送達 worker，已停止自動重試；目前不可發布。",
                        payload={"job_status": "FAILED", "research_state": "VERIFICATION_FAILED", "release_state": "LOCKED"},
                    )
                    record_audit_event(
                        session, project_id=job.project_id, actor_id="scheduler", actor_role="scheduler",
                        action="ANALYSIS_JOB_DEAD_LETTERED", resource_type="analysis_job", resource_id=job.id,
                        reason=message, metadata={"source": "OUTBOX_DISPATCH", "outbox_id": outbox.id, "attempt": outbox.attempts},
                    )
                summary["dead_lettered"] += 1
            else:
                outbox.status = "PENDING"
                outbox.next_attempt_at = _after(min(300, 2 ** min(outbox.attempts, 8)))
                observe_worker_event("outbox_dispatch_failed")
            if job is not None:
                record_audit_event(
                    session, project_id=job.project_id, actor_id="scheduler", actor_role="scheduler",
                    action="ANALYSIS_JOB_DISPATCH_FAILED", resource_type="analysis_job", resource_id=job.id,
                    reason=message, metadata={"outbox_id": outbox.id, "queue": queue, "attempt": outbox.attempts, "dead_lettered": outbox.status == "FAILED_STALE"},
                )
            if outbox.status == "PENDING":
                summary["pending"] += 1
            summary["failed_attempts"] += 1
        session.commit()
    refresh_job_health_metrics(session)
    return summary
