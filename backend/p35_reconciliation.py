"""Dead-letter quarantine and fail-closed background-job reconciliation."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .p1.db import (
    AnalysisJob,
    JobDeadLetter,
    JobOutbox,
    as_dict,
    create_notification,
    now_iso,
    new_id,
    record_audit_event,
)
from .p4_observability import observe_worker_event, refresh_job_health_metrics


def ensure_dead_letter(
    session: Session,
    job: AnalysisJob,
    *,
    source: str,
    reason: str,
    attempts: int = 0,
    payload: dict[str, Any] | None = None,
) -> JobDeadLetter:
    """Create or update one idempotent quarantine record for a job."""
    timestamp = now_iso()
    dead_letter = session.scalar(select(JobDeadLetter).where(JobDeadLetter.job_id == job.id))
    if dead_letter is None:
        dead_letter = JobDeadLetter(
            id=new_id("dead"), project_id=job.project_id, job_id=job.id,
            source=source, status="OPEN", reason=reason[:4000], attempts=max(0, attempts),
            payload_json=payload or {}, created_at=timestamp, updated_at=timestamp,
        )
        session.add(dead_letter)
    else:
        dead_letter.project_id = job.project_id
        dead_letter.source = source
        dead_letter.reason = reason[:4000]
        dead_letter.attempts = max(dead_letter.attempts, attempts)
        if payload:
            dead_letter.payload_json = payload
        dead_letter.updated_at = timestamp
        if dead_letter.status in {"RESOLVED", "REQUEUED"}:
            dead_letter.status = "OPEN"
            dead_letter.resolved_at = None
    session.flush()
    create_notification(
        session,
        project_id=job.project_id,
        job_id=job.id,
        kind="JOB_DEAD_LETTER",
        title="研究工作已隔離至 dead-letter",
        message="背景工作已停止自動重試，需由運維或研究負責人檢視後處理。",
        payload={
            "job_status": job.status,
            "dead_letter_id": dead_letter.id,
            "source": source,
            "release_state": "LOCKED",
            "scientific_release": False,
            "prediction_release": False,
        },
    )
    observe_worker_event("dead_lettered")
    return dead_letter


def dead_letter_counts(session: Session, project_id: str) -> dict[str, int]:
    return {
        status: int(
            session.scalar(
                select(func.count())
                .select_from(JobDeadLetter)
                .where(JobDeadLetter.project_id == project_id, JobDeadLetter.status == status)
            )
            or 0
        )
        for status in ("OPEN", "REQUEUED", "RESOLVED")
    }


def reconcile_failed_jobs(
    session: Session,
    *,
    project_id: str | None = None,
    limit: int = 100,
    actor_id: str = "p35-reconciler",
) -> dict[str, Any]:
    """Reconcile terminal failures without inventing or rerunning research output.

    The reconciler repairs durable bookkeeping only.  It confirms stale outbox
    failures in the dead-letter table, marks an actually pending outbox as
    requeued, resolves a dead-letter whose job later reached success, and leaves
    confirmed failures OPEN for explicit human handling.
    """
    scope = []
    if project_id:
        scope.append(AnalysisJob.project_id == project_id)
    scanned = confirmed_failed = requeued = resolved = orphaned = dead_lettered = 0

    stale_query = (
        select(JobOutbox)
        .join(AnalysisJob, JobOutbox.job_id == AnalysisJob.id)
        .where(JobOutbox.status == "FAILED_STALE", *scope)
        .order_by(JobOutbox.created_at)
        .limit(limit)
    )
    for outbox in session.scalars(stale_query):
        scanned += 1
        job = session.get(AnalysisJob, outbox.job_id)
        if job is None:
            continue
        existing = session.scalar(select(JobDeadLetter).where(JobDeadLetter.job_id == job.id))
        if existing is None:
            ensure_dead_letter(
                session, job, source="OUTBOX_DISPATCH", reason=outbox.last_error or "outbox dispatch attempts exhausted",
                attempts=outbox.attempts, payload={"outbox_id": outbox.id, "outbox_status": outbox.status},
            )
            dead_lettered += 1
        if job.status == "QUEUED":
            message = outbox.last_error or "outbox dispatch attempts exhausted"
            job.status = "FAILED"
            job.error_message = f"OUTBOX_DEAD_LETTER: {message}"[:4000]
            job.result_json = {
                "origin": "SYNTHETIC_ONLY", "scientific_release": False,
                "prediction_release": False, "error": job.error_message,
            }
            create_notification(
                session, project_id=job.project_id, job_id=job.id, kind="JOB_FAILED",
                title="研究工作投遞失敗",
                message="背景工作未能送達 worker，已停止自動重試；目前不可發布。",
                payload={"job_status": "FAILED", "research_state": "VERIFICATION_FAILED", "release_state": "LOCKED"},
            )
            confirmed_failed += 1
        record_audit_event(
            session, project_id=job.project_id, actor_id=actor_id, actor_role="reconciler",
            action="ANALYSIS_JOB_RECONCILED", resource_type="analysis_job", resource_id=job.id,
            metadata={"decision": "CONFIRMED_OUTBOX_DEAD_LETTER", "outbox_id": outbox.id, "outbox_attempts": outbox.attempts},
        )

    open_query = select(JobDeadLetter).where(JobDeadLetter.status == "OPEN").order_by(JobDeadLetter.created_at).limit(limit)
    if project_id:
        open_query = open_query.where(JobDeadLetter.project_id == project_id)
    for dead_letter in session.scalars(open_query):
        scanned += 1
        job = session.get(AnalysisJob, dead_letter.job_id)
        if job is None:
            dead_letter.status = "RESOLVED"
            dead_letter.resolved_at = now_iso()
            dead_letter.updated_at = now_iso()
            orphaned += 1
            continue
        if job.status == "SUCCEEDED":
            dead_letter.status = "RESOLVED"
            dead_letter.resolved_at = now_iso()
            dead_letter.updated_at = now_iso()
            resolved += 1
            record_audit_event(
                session, project_id=job.project_id, actor_id=actor_id, actor_role="reconciler",
                action="ANALYSIS_JOB_RECONCILED", resource_type="analysis_job", resource_id=job.id,
                metadata={"decision": "RESOLVED_AFTER_TERMINAL_SUCCESS", "dead_letter_id": dead_letter.id},
            )
            continue
        if job.status == "QUEUED":
            outbox = session.scalar(select(JobOutbox).where(JobOutbox.job_id == job.id))
            if outbox is not None and outbox.status == "PENDING":
                dead_letter.status = "REQUEUED"
                dead_letter.updated_at = now_iso()
                requeued += 1
                record_audit_event(
                    session, project_id=job.project_id, actor_id=actor_id, actor_role="reconciler",
                    action="ANALYSIS_JOB_RECONCILED", resource_type="analysis_job", resource_id=job.id,
                    metadata={"decision": "REQUEUED_PENDING_OUTBOX", "dead_letter_id": dead_letter.id, "outbox_id": outbox.id},
                )
                continue
        if job.status == "FAILED":
            confirmed_failed += 1

    session.commit()
    refresh_job_health_metrics(session)
    sample_query = select(JobDeadLetter).where(JobDeadLetter.status == "OPEN").limit(5)
    if project_id:
        sample_query = sample_query.where(JobDeadLetter.project_id == project_id)
    return {
        "status": "OK",
        "scope": project_id or "*",
        "scanned": scanned,
        "dead_lettered": dead_lettered,
        "confirmed_failed": confirmed_failed,
        "requeued": requeued,
        "resolved": resolved,
        "orphaned": orphaned,
        "dead_letters": dead_letter_counts(session, project_id) if project_id else None,
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
        "sample": [as_dict(item) for item in session.scalars(sample_query)],
    }
