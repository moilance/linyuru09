"""Safe worker seam for P2/P3 research execution.

P1 only persists a job and returns 202.  No request handler executes the
original research engine, arbitrary Python, SQL, or shell commands.  A future
Celery worker can call ``claim_next_job`` and invoke the allow-listed adapter.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import AnalysisJob, now_iso


def claim_next_job(session: Session, worker_id: str) -> AnalysisJob | None:
    job = session.scalar(
        select(AnalysisJob).where(AnalysisJob.status == "QUEUED").order_by(AnalysisJob.created_at).limit(1)
    )
    if job is None:
        return None
    job.status = "RUNNING"
    job.claimed_at = now_iso()
    job.heartbeat_at = now_iso()
    session.commit()
    return job


def heartbeat(session: Session, job: AnalysisJob) -> None:
    job.heartbeat_at = now_iso()
    session.commit()

