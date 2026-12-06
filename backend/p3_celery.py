"""Celery integration for P3 durable research jobs.

Celery is optional in the local P1/P2 environment.  When the dependency or
broker is unavailable this module exposes a fail-closed state; API requests
remain durable in the database outbox and never execute research inline.
"""

from __future__ import annotations

from typing import Any, Optional

from .p1.config import settings
from .p3_retry import WorkerRetryableError, worker_retry_delay, worker_retry_limit
from .p35_reconciliation import ensure_dead_letter
from .p4_observability import observe_worker_event, refresh_job_health_metrics

try:
    from celery import Celery
except ImportError:  # pragma: no cover - exercised by the dependency audit
    Celery = None  # type: ignore[assignment,misc]


celery_app: Optional[Any]
if Celery is None:
    celery_app = None
else:
    celery_app = Celery(
        settings.service_name,
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
        include=["backend.p3_celery"],
    )
    celery_app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        task_track_started=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        broker_connection_retry_on_startup=True,
        broker_connection_timeout=2,
        broker_connection_max_retries=0,
        task_default_queue="aqua-research",
        result_expires=86400,
        task_always_eager=settings.celery_task_always_eager,
    )


def celery_available() -> bool:
    return celery_app is not None


def broker_connected() -> bool:
    """Probe the configured broker without sending a task or enabling eager mode."""
    if celery_app is None or not settings.celery_broker_url:
        return False
    try:
        with celery_app.connection_for_read() as connection:
            connection.ensure_connection(max_retries=0, timeout=2)
        return True
    except Exception:
        return False


def dispatch_task(job_id: str, *, task_id: Optional[str] = None, queue: str = "aqua-research") -> str:
    if celery_app is None:
        raise RuntimeError("Celery 套件未安裝；工作已保留於 database outbox。")
    result = celery_app.send_task("aqua_research.execute_analysis_job", args=[job_id], task_id=task_id, queue=queue)
    return str(result.id)


def _handle_worker_retry(task: Any, session: Any, job: Any, worker_id: str, error: WorkerRetryableError) -> dict[str, Any]:
    """Request bounded Celery retry, or fail terminally after the limit."""
    from .p1.db import as_dict, create_notification, record_audit_event
    from .p3_runtime import finish_attempt

    retry_no = int(getattr(task.request, "retries", 0))
    max_retries = worker_retry_limit(job.parameters_json)
    if retry_no < max_retries:
        delay = worker_retry_delay(retry_no)
        observe_worker_event("worker_retry_requested")
        record_audit_event(
            session, project_id=job.project_id, actor_id=worker_id, actor_role="worker",
            action="ANALYSIS_JOB_RETRY_REQUESTED", resource_type="analysis_job", resource_id=job.id,
            reason=str(error), metadata={"retry_no": retry_no, "max_retries": max_retries, "countdown": delay},
        )
        session.commit()
        refresh_job_health_metrics(session)
        raise task.retry(exc=error, countdown=delay, max_retries=max_retries)

    job.status = "FAILED"
    job.error_message = f"Worker retry exhausted：{error}"[:4000]
    job.result_json = {
        "origin": "SYNTHETIC_ONLY", "scientific_release": False,
        "prediction_release": False, "error": job.error_message,
    }
    finish_attempt(session, job.id, "FAILED", job.error_message)
    ensure_dead_letter(
        session, job, source="WORKER_RETRY_EXHAUSTED", reason=job.error_message,
        attempts=retry_no, payload={"max_retries": max_retries, "worker_id": worker_id},
    )
    record_audit_event(
        session, project_id=job.project_id, actor_id=worker_id, actor_role="worker",
        action="ANALYSIS_JOB_RETRY_EXHAUSTED", resource_type="analysis_job", resource_id=job.id,
        reason=job.error_message, metadata={"retry_no": retry_no, "max_retries": max_retries},
    )
    record_audit_event(
        session, project_id=job.project_id, actor_id=worker_id, actor_role="worker",
        action="ANALYSIS_JOB_DEAD_LETTERED", resource_type="analysis_job", resource_id=job.id,
        reason=job.error_message, metadata={"source": "WORKER_RETRY_EXHAUSTED", "retry_no": retry_no},
    )
    observe_worker_event("worker_retry_exhausted")
    create_notification(
        session, project_id=job.project_id, job_id=job.id, kind="JOB_FAILED",
        title="研究工作重試次數已用盡", message="背景工作重試後仍未完成；目前不可發布。",
        payload={"job_status": "FAILED", "research_state": "VERIFICATION_FAILED", "release_state": "LOCKED"},
    )
    session.commit()
    refresh_job_health_metrics(session)
    return {"job": as_dict(job), "status": "RETRY_EXHAUSTED", "worker": "CELERY"}


if celery_app is not None:
    @celery_app.task(bind=True, name="aqua_research.execute_analysis_job", acks_late=True)
    def execute_analysis_job(self: Any, job_id: str) -> dict[str, Any]:
        from .p1.db import AnalysisJob, SessionLocal, as_dict, create_notification, record_audit_event, set_session_context
        from .p3_runtime import finish_attempt
        from .p2_worker import run_job_once

        with SessionLocal() as session:
            set_session_context(session, "*", worker=True)
            job = session.get(AnalysisJob, job_id)
            if job is None:
                return {"status": "MISSING_JOB", "job_id": job_id}
            set_session_context(session, job.project_id, worker=True)
            worker_id = f"celery:{self.request.id}"
            try:
                result = run_job_once(session, job_id=job_id, worker_id=worker_id)
            except WorkerRetryableError as exc:
                return _handle_worker_retry(self, session, job, worker_id, exc)
            return {"job": result.get("job", as_dict(job)), "worker": "CELERY"}
