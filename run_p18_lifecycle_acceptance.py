"""Exercise worker, watchdog and audit lifecycle events with synthetic jobs."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from sqlalchemy import select

from backend.p1.config import settings
from backend.p1.db import AnalysisJob, AuditEvent, SessionLocal, Snapshot, init_schema, new_id, now_iso
from backend.p2_worker import run_job_once
from backend.p3_runtime import watchdog_once
from backend.p3_dispatch import dispatch_pending_once, enqueue_job
import backend.p3_dispatch as dispatch_module


def main() -> int:
    if not settings.synthetic_mode:
        raise RuntimeError("P18 acceptance is synthetic-only; set SYNTHETIC_MODE=true.")
    init_schema()
    snapshot_id = new_id("snap")
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        session.add(Snapshot(id=snapshot_id, project_id="SYNTHETIC-PROJECT", name="P18 lifecycle", created_by="p18-runtime", created_at=now_iso(), manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="9" * 64))
        session.add(AnalysisJob(id=job_id, project_id="SYNTHETIC-PROJECT", snapshot_id=snapshot_id, job_type="biostatistics", status="QUEUED", idempotency_key="p18-" + uuid.uuid4().hex, parameters_json={"engine_mode": "demo"}, created_by="p18-runtime", created_at=now_iso()))
    result = run_job_once(SessionLocal(), job_id=job_id, output_root=Path(settings.research_output_dir) / "p18", worker_id="p18-worker")
    with SessionLocal() as session:
        lifecycle = list(session.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == job_id).order_by(AuditEvent.created_at, AuditEvent.id)))
    failed_id = new_id("job")
    with SessionLocal.begin() as session:
        failed_snapshot = Snapshot(id=new_id("snap"), project_id="SYNTHETIC-PROJECT", name="P18 worker failure", created_by="p18-runtime", created_at=now_iso(), manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="b" * 64)
        session.add(failed_snapshot)
        session.add(AnalysisJob(id=failed_id, project_id="SYNTHETIC-PROJECT", snapshot_id=failed_snapshot.id, job_type="biostatistics", status="QUEUED", idempotency_key="p18-failed-" + uuid.uuid4().hex, parameters_json={"engine_mode": "not-allowlisted"}, created_by="p18-runtime", created_at=now_iso()))
    failed_result = run_job_once(SessionLocal(), job_id=failed_id, output_root=Path(settings.research_output_dir) / "p18", worker_id="p18-worker")
    with SessionLocal() as session:
        failed_events = list(session.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == failed_id)))
    dispatch_success_id = new_id("job")
    dispatch_failure_id = new_id("job")
    with SessionLocal.begin() as session:
        success_snapshot = Snapshot(id=new_id("snap"), project_id="SYNTHETIC-PROJECT", name="P18 dispatch success", created_by="p18-runtime", created_at=now_iso(), manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="c" * 64)
        failure_snapshot = Snapshot(id=new_id("snap"), project_id="SYNTHETIC-PROJECT", name="P18 dispatch failure", created_by="p18-runtime", created_at=now_iso(), manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="d" * 64)
        session.add_all([success_snapshot, failure_snapshot])
        session.add_all([
            AnalysisJob(id=dispatch_success_id, project_id="SYNTHETIC-PROJECT", snapshot_id=success_snapshot.id, job_type="biostatistics", status="QUEUED", idempotency_key="p18-dispatch-success-" + uuid.uuid4().hex, parameters_json={"engine_mode": "demo"}, created_by="p18-runtime", created_at=now_iso()),
            AnalysisJob(id=dispatch_failure_id, project_id="SYNTHETIC-PROJECT", snapshot_id=failure_snapshot.id, job_type="biostatistics", status="QUEUED", idempotency_key="p18-dispatch-failure-" + uuid.uuid4().hex, parameters_json={"engine_mode": "demo"}, created_by="p18-runtime", created_at=now_iso()),
        ])
        session.flush()
        enqueue_job(session, session.get(AnalysisJob, dispatch_success_id))
        enqueue_job(session, session.get(AnalysisJob, dispatch_failure_id))
    original_available = dispatch_module.celery_available
    original_dispatch = dispatch_module.dispatch_task
    try:
        dispatch_module.celery_available = lambda: True
        dispatch_module.dispatch_task = lambda *args, **kwargs: None
        dispatch_success = dispatch_pending_once(SessionLocal(), job_id=dispatch_success_id)
        dispatch_module.celery_available = lambda: False
        dispatch_failure = dispatch_pending_once(SessionLocal(), job_id=dispatch_failure_id)
    finally:
        dispatch_module.celery_available = original_available
        dispatch_module.dispatch_task = original_dispatch
    with SessionLocal() as session:
        dispatch_success_events = list(session.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == dispatch_success_id)))
        dispatch_failure_events = list(session.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == dispatch_failure_id)))
    stale_id = new_id("job")
    with SessionLocal.begin() as session:
        stale_snapshot = Snapshot(id=new_id("snap"), project_id="SYNTHETIC-PROJECT", name="P18 watchdog", created_by="p18-runtime", created_at=now_iso(), manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="a" * 64)
        session.add(stale_snapshot)
        session.add(AnalysisJob(id=stale_id, project_id="SYNTHETIC-PROJECT", snapshot_id=stale_snapshot.id, job_type="ml", status="RUNNING", idempotency_key="p18-stale-" + uuid.uuid4().hex, parameters_json={}, created_by="p18-runtime", created_at=now_iso(), heartbeat_at="2020-01-01T00:00:00+00:00"))
    watchdog = watchdog_once(SessionLocal(), timeout_seconds=1)
    with SessionLocal() as session:
        watchdog_events = list(session.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == stale_id)))
    payload = {
        "status": "PASS" if result["job"]["status"] == "SUCCEEDED" and {"ANALYSIS_JOB_RUNNING", "ANALYSIS_JOB_SUCCEEDED"}.issubset(lifecycle) and failed_result["job"]["status"] == "FAILED" and {"ANALYSIS_JOB_RUNNING", "ANALYSIS_JOB_FAILED"}.issubset(failed_events) and dispatch_success["dispatched"] == 1 and "ANALYSIS_JOB_DISPATCHED" in dispatch_success_events and dispatch_failure["failed_attempts"] == 1 and "ANALYSIS_JOB_DISPATCH_FAILED" in dispatch_failure_events and watchdog["stale_failed"] >= 1 and "ANALYSIS_JOB_WATCHDOG_FAILED" in watchdog_events else "FAIL",
        "scope": "LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE",
        "job_id": job_id,
        "job_status": result["job"]["status"],
        "lifecycle_events": lifecycle,
        "failed_job": {"status": failed_result["job"]["status"], "events": failed_events},
        "dispatch": {"success": dispatch_success, "success_events": dispatch_success_events, "failure": dispatch_failure, "failure_events": dispatch_failure_events},
        "watchdog": watchdog,
        "watchdog_events": watchdog_events,
        "release": {"origin": "SYNTHETIC_ONLY", "scientific_release": False, "prediction_release": False, "release_state": "LOCKED"},
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
