from __future__ import annotations

import os
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////tmp/p35_dead_letter_{uuid.uuid4().hex}.sqlite3")
os.environ.setdefault("P2_OUTPUT_DIR", f"/tmp/p35_runs_{uuid.uuid4().hex}")

from backend.p1.app import app  # noqa: E402
from backend.p1.config import settings  # noqa: E402
from backend.p1.db import AnalysisJob, AuditEvent, JobAttempt, JobDeadLetter, JobOutbox, SessionLocal, Snapshot, init_schema, new_id, now_iso  # noqa: E402
from backend.p2_worker import WorkerRetryableError  # noqa: E402
from backend.p3_celery import _handle_worker_retry  # noqa: E402
from backend.p3_dispatch import dispatch_pending_once, enqueue_job  # noqa: E402
from backend.p3_runtime import watchdog_once  # noqa: E402
from backend.p35_reconciliation import ensure_dead_letter, reconcile_failed_jobs  # noqa: E402
import backend.p3_dispatch as dispatch_module  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402


client = TestClient(app)
ADMIN = {"X-User-ID": "p35-admin", "X-Role": "system_admin", "X-Project-ID": "SYNTHETIC-PROJECT"}
VIEWER = {"X-User-ID": "p35-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}


def add_job(*, status: str = "QUEUED", heartbeat_at: str | None = None) -> str:
    snapshot_id = new_id("snap")
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        session.add(Snapshot(
            id=snapshot_id, project_id="SYNTHETIC-PROJECT", name="P35 snapshot", created_by="p35-test",
            created_at=now_iso(), manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="5" * 64,
        ))
        session.add(AnalysisJob(
            id=job_id, project_id="SYNTHETIC-PROJECT", snapshot_id=snapshot_id, job_type="biostatistics",
            status=status, idempotency_key=f"p35-{uuid.uuid4().hex}", parameters_json={"engine_mode": "demo"},
            created_by="p35-test", created_at=now_iso(), heartbeat_at=heartbeat_at,
        ))
    return job_id


def test_outbox_attempt_exhaustion_quarantines_once_and_reconciliation_confirms(monkeypatch: pytest.MonkeyPatch) -> None:
    init_schema()
    job_id = add_job()
    with SessionLocal.begin() as session:
        enqueue_job(session, session.get(AnalysisJob, job_id))

    original_limit = settings.max_dispatch_attempts
    object.__setattr__(settings, "max_dispatch_attempts", 1)
    try:
        monkeypatch.setattr(dispatch_module, "celery_available", lambda: False)
        with SessionLocal() as session:
            summary = dispatch_pending_once(session, job_id=job_id)
            job = session.get(AnalysisJob, job_id)
            outbox = session.scalar(select(JobOutbox).where(JobOutbox.job_id == job_id))
            dead_letter = session.scalar(select(JobDeadLetter).where(JobDeadLetter.job_id == job_id))
        assert summary["dead_lettered"] == 1
        assert job is not None and job.status == "FAILED"
        assert outbox is not None and outbox.status == "FAILED_STALE"
        assert dead_letter is not None and dead_letter.source == "OUTBOX_DISPATCH" and dead_letter.status == "OPEN"

        with SessionLocal() as session:
            reconciliation = reconcile_failed_jobs(session, project_id="SYNTHETIC-PROJECT")
        assert reconciliation["confirmed_failed"] >= 1
        with SessionLocal() as session:
            assert len(list(session.scalars(select(JobDeadLetter).where(JobDeadLetter.job_id == job_id)))) == 1
            actions = list(session.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == job_id)))
        assert "ANALYSIS_JOB_DEAD_LETTERED" in actions
        assert "ANALYSIS_JOB_RECONCILED" in actions
    finally:
        object.__setattr__(settings, "max_dispatch_attempts", original_limit)


def test_celery_retry_exhaustion_creates_dead_letter_and_notification() -> None:
    init_schema()
    job_id = add_job(status="RUNNING")
    with SessionLocal.begin() as session:
        session.add(JobAttempt(
            id=new_id("attempt"), job_id=job_id, attempt_no=1, worker_id="p35-celery",
            status="RUNNING", started_at=now_iso(), heartbeat_at=now_iso(),
        ))

    class FakeTask:
        request = SimpleNamespace(retries=3)

    with SessionLocal() as session:
        job = session.get(AnalysisJob, job_id)
        assert job is not None
        result = _handle_worker_retry(FakeTask(), session, job, "celery:p35", WorkerRetryableError("permanent synthetic failure"))
    with SessionLocal() as session:
        job = session.get(AnalysisJob, job_id)
        dead_letter = session.scalar(select(JobDeadLetter).where(JobDeadLetter.job_id == job_id))
        attempt = session.scalar(select(JobAttempt).where(JobAttempt.job_id == job_id))
    assert result["status"] == "RETRY_EXHAUSTED"
    assert job is not None and job.status == "FAILED"
    assert dead_letter is not None and dead_letter.source == "WORKER_RETRY_EXHAUSTED"
    assert attempt is not None and attempt.status == "FAILED"


def test_watchdog_quarantines_stale_job_and_reconciliation_requeues_pending_outbox() -> None:
    init_schema()
    stale_job_id = add_job(status="RUNNING", heartbeat_at="2020-01-01T00:00:00+00:00")
    with SessionLocal() as session:
        result = watchdog_once(session, timeout_seconds=1)
        dead_letter = session.scalar(select(JobDeadLetter).where(JobDeadLetter.job_id == stale_job_id))
    assert result["dead_lettered"] >= 1
    assert dead_letter is not None and dead_letter.source == "WATCHDOG_STALE"

    queued_job_id = add_job(status="QUEUED")
    with SessionLocal.begin() as session:
        job = session.get(AnalysisJob, queued_job_id)
        assert job is not None
        enqueue_job(session, job)
        ensure_dead_letter(session, job, source="MANUAL_RECONCILIATION", reason="synthetic quarantine", attempts=1)
    with SessionLocal() as session:
        reconciliation = reconcile_failed_jobs(session, project_id="SYNTHETIC-PROJECT")
        dead_letter = session.scalar(select(JobDeadLetter).where(JobDeadLetter.job_id == queued_job_id))
    assert reconciliation["requeued"] >= 1
    assert dead_letter is not None and dead_letter.status == "REQUEUED"


def test_operations_dead_letter_scope_reconcile_and_metrics() -> None:
    init_schema()
    response = client.get("/api/v1/operations/dead-letters", headers=VIEWER)
    assert response.status_code == 200
    assert response.json()["release_state"] == "LOCKED"
    denied = client.post("/api/v1/operations/reconcile", headers=VIEWER)
    assert denied.status_code == 403
    allowed = client.post("/api/v1/operations/reconcile", headers=ADMIN)
    assert allowed.status_code == 200
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    body = metrics.text
    assert "aqua_worker_events_total" in body
    assert "aqua_open_dead_letters" in body
