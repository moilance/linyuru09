"""Celery integration for P3 durable research jobs.

Celery is optional in the local P1/P2 environment.  When the dependency or
broker is unavailable this module exposes a fail-closed state; API requests
remain durable in the database outbox and never execute research inline.
"""

from __future__ import annotations

from typing import Any, Optional

from .p1.config import settings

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


if celery_app is not None:
    @celery_app.task(bind=True, name="aqua_research.execute_analysis_job", acks_late=True)
    def execute_analysis_job(self: Any, job_id: str) -> dict[str, Any]:
        from .p1.db import AnalysisJob, SessionLocal, as_dict, set_session_context
        from .p2_worker import run_job_once

        with SessionLocal() as session:
            set_session_context(session, "*", worker=True)
            job = session.get(AnalysisJob, job_id)
            if job is None:
                return {"status": "MISSING_JOB", "job_id": job_id}
            set_session_context(session, job.project_id, worker=True)
            result = run_job_once(session, job_id=job_id, worker_id=f"celery:{self.request.id}")
            return {"job": result.get("job", as_dict(job)), "worker": "CELERY"}
