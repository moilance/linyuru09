"""Leader lease, worker attempts and fail-closed watchdog primitives."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .p1.config import settings
from .p1.db import AnalysisJob, JobAttempt, JobOutbox, SchedulerLease, create_notification, new_id, now_iso, record_audit_event
from .p3_dispatch import dispatch_pending_once
from .p35_reconciliation import ensure_dead_letter
from .p4_observability import observe_worker_event, refresh_job_health_metrics


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def acquire_lease(session: Session, *, name: str, holder_id: str, lease_seconds: int | None = None) -> bool:
    now = datetime.now(timezone.utc)
    seconds = lease_seconds or settings.scheduler_lease_seconds
    lease = session.scalar(select(SchedulerLease).where(SchedulerLease.name == name).with_for_update())
    if lease is not None and lease.holder_id != holder_id and (_parse(lease.lease_until) or now) > now:
        session.rollback()
        return False
    if lease is None:
        lease = SchedulerLease(name=name, holder_id=holder_id, lease_until="", heartbeat_at="", updated_at="")
        session.add(lease)
    lease.holder_id = holder_id
    lease.lease_until = (now + timedelta(seconds=seconds)).isoformat()
    lease.heartbeat_at = now.isoformat()
    lease.updated_at = now.isoformat()
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = session.scalar(select(SchedulerLease).where(SchedulerLease.name == name).with_for_update())
        if existing is not None and existing.holder_id != holder_id and (_parse(existing.lease_until) or now) > now:
            return False
        raise
    return True


def start_attempt(session: Session, job: AnalysisJob, worker_id: str) -> JobAttempt:
    previous = session.scalar(select(JobAttempt).where(JobAttempt.job_id == job.id).order_by(JobAttempt.attempt_no.desc()).limit(1))
    attempt = JobAttempt(
        id=new_id("attempt"), job_id=job.id, attempt_no=(previous.attempt_no + 1 if previous else 1),
        worker_id=worker_id, status="RUNNING", started_at=now_iso(), heartbeat_at=now_iso(),
    )
    session.add(attempt)
    session.commit()
    return attempt


def finish_attempt(session: Session, job_id: str, status: str, error_message: str | None = None) -> None:
    attempt = session.scalar(select(JobAttempt).where(JobAttempt.job_id == job_id, JobAttempt.status == "RUNNING").order_by(JobAttempt.attempt_no.desc()).limit(1))
    if attempt is None:
        return
    attempt.status = status
    attempt.finished_at = now_iso()
    attempt.heartbeat_at = now_iso()
    attempt.error_message = error_message[:4000] if error_message else None


def scheduler_once(session: Session, *, holder_id: str, force: bool = False) -> dict[str, Any]:
    if not settings.scheduler_enabled and not force:
        return {"status": "DISABLED", "leader": False, "dispatched": 0}
    if not acquire_lease(session, name="analysis-scheduler", holder_id=holder_id):
        return {"status": "NOT_LEADER", "leader": False, "dispatched": 0}
    dispatch = dispatch_pending_once(session)
    return {"status": "LEADER_ACTIVE", "leader": True, **dispatch}


def watchdog_once(session: Session, *, timeout_seconds: int | None = None) -> dict[str, Any]:
    timeout = timeout_seconds or settings.watchdog_timeout_seconds
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=timeout)
    stale = []
    for job in session.scalars(select(AnalysisJob).where(AnalysisJob.status == "RUNNING")):
        heartbeat = _parse(job.heartbeat_at)
        if heartbeat is None or heartbeat < cutoff:
            stale.append(job)
    dead_lettered = 0
    for job in stale:
        message = f"WATCHDOG_STALE: heartbeat 超過 {timeout} 秒；已 fail-closed，需人工檢視後重新建立 job。"
        job.status = "FAILED"
        job.error_message = message
        job.result_json = {"origin": "SYNTHETIC_ONLY", "scientific_release": False, "prediction_release": False, "error": message}
        outbox = session.scalar(select(JobOutbox).where(JobOutbox.job_id == job.id))
        if outbox and outbox.status == "DISPATCHED":
            outbox.status = "FAILED_STALE"
            outbox.last_error = message
        finish_attempt(session, job.id, "FAILED", message)
        ensure_dead_letter(
            session, job, source="WATCHDOG_STALE", reason=message,
            attempts=1, payload={"timeout_seconds": timeout, "heartbeat_at": job.heartbeat_at},
        )
        create_notification(
            session, project_id=job.project_id, job_id=job.id, kind="JOB_FAILED",
            title="研究工作 heartbeat 已逾時",
            message="背景工作已被 watchdog fail-closed；目前不可發布。",
            payload={"job_status": "FAILED", "research_state": "VERIFICATION_FAILED", "release_state": "LOCKED"},
        )
        record_audit_event(
            session, project_id=job.project_id, actor_id="watchdog", actor_role="watchdog",
            action="ANALYSIS_JOB_WATCHDOG_FAILED", resource_type="analysis_job", resource_id=job.id,
            reason=message, metadata={"timeout_seconds": timeout},
        )
        record_audit_event(
            session, project_id=job.project_id, actor_id="watchdog", actor_role="watchdog",
            action="ANALYSIS_JOB_DEAD_LETTERED", resource_type="analysis_job", resource_id=job.id,
            reason=message, metadata={"source": "WATCHDOG_STALE", "timeout_seconds": timeout},
        )
        observe_worker_event("watchdog_dead_lettered")
        dead_lettered += 1
    session.commit()
    refresh_job_health_metrics(session)
    scanned_jobs = session.scalars(
        select(AnalysisJob).where(AnalysisJob.status.in_(["RUNNING", "SUCCEEDED", "FAILED"]))
    )
    scanned_count = len(list(scanned_jobs))
    return {"status": "OK", "scanned": scanned_count, "stale_failed": len(stale), "dead_lettered": dead_lettered, "timeout_seconds": timeout}
