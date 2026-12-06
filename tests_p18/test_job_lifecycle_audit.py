from __future__ import annotations

import os
import uuid
from pathlib import Path

from sqlalchemy import select


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p18_lifecycle_{uuid.uuid4().hex}.db")
os.environ.setdefault("P2_OUTPUT_DIR", str(Path('/private/tmp') / ('p18_runs_' + uuid.uuid4().hex)))

from backend.p1.db import AnalysisJob, AuditEvent, SessionLocal, Snapshot, init_schema, new_id, now_iso  # noqa: E402
from backend.p2_worker import run_job_once  # noqa: E402
from backend.p3_runtime import watchdog_once  # noqa: E402
from backend.p3_dispatch import dispatch_pending_once, enqueue_job  # noqa: E402
import backend.p3_dispatch as dispatch_module  # noqa: E402


def add_job(*, engine_mode: str = "demo", status: str = "QUEUED", heartbeat_at: str | None = None) -> str:
    snapshot_id = new_id("snap")
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        session.add(Snapshot(id=snapshot_id, project_id="SYNTHETIC-PROJECT", name="P18 lifecycle", created_by="p18-test", created_at=now_iso(), manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="8" * 64))
        session.add(AnalysisJob(id=job_id, project_id="SYNTHETIC-PROJECT", snapshot_id=snapshot_id, job_type="biostatistics", status=status, idempotency_key="p18-" + uuid.uuid4().hex, parameters_json={"engine_mode": engine_mode}, created_by="p18-test", created_at=now_iso(), heartbeat_at=heartbeat_at))
    return job_id


def actions(job_id: str) -> list[str]:
    with SessionLocal() as session:
        return list(session.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == job_id).order_by(AuditEvent.created_at, AuditEvent.id)))


def test_worker_lifecycle_is_audited(tmp_path: Path) -> None:
    init_schema()
    job_id = add_job()
    result = run_job_once(SessionLocal(), job_id=job_id, output_root=tmp_path / "runs", worker_id="p18-worker")
    assert result["job"]["status"] == "SUCCEEDED"
    assert {"ANALYSIS_JOB_RUNNING", "ANALYSIS_JOB_SUCCEEDED"}.issubset(actions(job_id))


def test_worker_failure_is_audited() -> None:
    init_schema()
    job_id = add_job(engine_mode="not-allowlisted")
    result = run_job_once(SessionLocal(), job_id=job_id, output_root=Path('/private/tmp') / 'p18-failure', worker_id="p18-worker")
    assert result["job"]["status"] == "FAILED"
    assert {"ANALYSIS_JOB_RUNNING", "ANALYSIS_JOB_FAILED"}.issubset(actions(job_id))


def test_scheduler_dispatch_success_and_failure_are_audited(monkeypatch) -> None:
    init_schema()
    success_job_id = add_job()
    failure_job_id = add_job()
    with SessionLocal.begin() as session:
        enqueue_job(session, session.get(AnalysisJob, success_job_id))
        enqueue_job(session, session.get(AnalysisJob, failure_job_id))

    monkeypatch.setattr(dispatch_module, "celery_available", lambda: True)
    monkeypatch.setattr(dispatch_module, "dispatch_task", lambda *args, **kwargs: None)
    with SessionLocal() as session:
        success = dispatch_pending_once(session, job_id=success_job_id)
    assert success["dispatched"] == 1
    assert "ANALYSIS_JOB_DISPATCHED" in actions(success_job_id)

    monkeypatch.setattr(dispatch_module, "celery_available", lambda: False)
    with SessionLocal() as session:
        failure = dispatch_pending_once(session, job_id=failure_job_id)
    assert failure["failed_attempts"] == 1
    assert "ANALYSIS_JOB_DISPATCH_FAILED" in actions(failure_job_id)


def test_watchdog_failure_is_audited() -> None:
    init_schema()
    job_id = add_job(status="RUNNING", heartbeat_at="2020-01-01T00:00:00+00:00")
    with SessionLocal() as session:
        result = watchdog_once(session, timeout_seconds=1)
    assert result["stale_failed"] >= 1
    assert "ANALYSIS_JOB_WATCHDOG_FAILED" in actions(job_id)
