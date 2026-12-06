from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p34_delivery_{uuid.uuid4().hex}.sqlite3")
os.environ.setdefault("P2_OUTPUT_DIR", str(Path("/private/tmp") / f"p34_runs_{uuid.uuid4().hex}"))

from backend.p1.app import app  # noqa: E402
from backend.p1.db import AnalysisJob, AuditEvent, JobAttempt, JobOutbox, SessionLocal, Snapshot, init_schema, new_id, now_iso  # noqa: E402
from backend.p2_worker import WorkerRetryableError, _claim, run_job_once  # noqa: E402
from backend.p3_celery import _handle_worker_retry  # noqa: E402
from backend.p3_dispatch import dispatch_pending_once, enqueue_job  # noqa: E402
import backend.p2_worker as worker_module  # noqa: E402
import backend.p3_dispatch as dispatch_module  # noqa: E402
from tests_p30.test_snapshot_manifest_verification import freeze_one  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402


client = TestClient(app)
ANALYST = {"X-User-ID": "p34-analyst", "X-Role": "analyst", "X-Project-ID": "SYNTHETIC-PROJECT"}


def add_job(*, status: str = "QUEUED", parameters: dict | None = None) -> str:
    snapshot_id = new_id("snap")
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        session.add(Snapshot(
            id=snapshot_id, project_id="SYNTHETIC-PROJECT", name="P34 delivery snapshot", created_by="p34-test",
            created_at=now_iso(), manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="4" * 64,
        ))
        session.add(AnalysisJob(
            id=job_id, project_id="SYNTHETIC-PROJECT", snapshot_id=snapshot_id, job_type="biostatistics",
            status=status, idempotency_key=f"p34-{uuid.uuid4().hex}", parameters_json=parameters or {"engine_mode": "demo"},
            created_by="p34-test", created_at=now_iso(),
        ))
    return job_id


def queue_valid_job() -> str:
    snapshot_id = freeze_one()
    response = client.post("/api/v1/analysis-jobs", headers=ANALYST, json={
        "snapshot_id": snapshot_id, "job_type": "biostatistics", "idempotency_key": f"p34-api-{uuid.uuid4().hex}",
        "parameters": {"engine_mode": "demo"},
    })
    assert response.status_code == 202, response.text
    return response.json()["job"]["id"]


def test_atomic_claim_allows_only_one_worker() -> None:
    init_schema()
    job_id = add_job()

    def claim(worker_id: str) -> str | None:
        with SessionLocal() as session:
            job = _claim(session, job_id=job_id, worker_id=worker_id)
            return job.id if job else None

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(claim, ["p34-worker-a", "p34-worker-b"]))
    assert sorted(item for item in results if item is not None) == [job_id]
    assert results.count(None) == 1
    with SessionLocal() as session:
        attempts = list(session.scalars(select(JobAttempt).where(JobAttempt.job_id == job_id)))
        job = session.get(AnalysisJob, job_id)
    assert job is not None and job.status == "RUNNING"
    assert len(attempts) == 1


def test_duplicate_delivery_is_ignored_and_audited() -> None:
    init_schema()
    job_id = add_job(status="SUCCEEDED")
    result = run_job_once(SessionLocal(), job_id=job_id, worker_id="p34-duplicate")
    assert result["status"] == "DUPLICATE_DELIVERY_IGNORED"
    with SessionLocal() as session:
        event = session.scalar(select(AuditEvent).where(
            AuditEvent.action == "ANALYSIS_JOB_DUPLICATE_DELIVERY_IGNORED", AuditEvent.resource_id == job_id,
        ))
    assert event is not None
    assert event.metadata_json["idempotent"] is True


def test_enqueue_and_dispatch_are_idempotent(monkeypatch: pytest.MonkeyPatch) -> None:
    init_schema()
    job_id = add_job()
    with SessionLocal.begin() as session:
        first = enqueue_job(session, session.get(AnalysisJob, job_id))
        second = enqueue_job(session, session.get(AnalysisJob, job_id))
        assert first.id == second.id

    dispatched: list[tuple[str, str]] = []
    monkeypatch.setattr(dispatch_module, "celery_available", lambda: True)
    monkeypatch.setattr(dispatch_module, "dispatch_task", lambda target, *, task_id=None, queue="aqua-research": dispatched.append((target, str(task_id))) or str(task_id))
    with SessionLocal() as session:
        first_summary = dispatch_pending_once(session, job_id=job_id)
        second_summary = dispatch_pending_once(session, job_id=job_id)
        outbox = session.scalar(select(JobOutbox).where(JobOutbox.job_id == job_id))
    assert first_summary["dispatched"] == 1
    assert second_summary["inspected"] == 0
    assert dispatched == [(job_id, first.id)]
    assert outbox is not None and outbox.status == "DISPATCHED" and outbox.attempts == 1


def test_worker_transient_failure_returns_to_queue_and_celery_requests_retry(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    init_schema()
    job_id = queue_valid_job()

    def transient_failure(*_args, **_kwargs):
        raise WorkerRetryableError("synthetic transient broker-side engine failure")

    monkeypatch.setattr(worker_module, "run_allowlisted", transient_failure)
    with pytest.raises(WorkerRetryableError):
        run_job_once(SessionLocal(), job_id=job_id, output_root=tmp_path / "p34-retry", worker_id="p34-retry-worker")
    with SessionLocal() as session:
        job = session.get(AnalysisJob, job_id)
        attempt = session.scalar(select(JobAttempt).where(JobAttempt.job_id == job_id))
        scheduled = session.scalar(select(AuditEvent).where(
            AuditEvent.action == "ANALYSIS_JOB_RETRY_SCHEDULED", AuditEvent.resource_id == job_id,
        ))
        retry_request = session.scalar(select(AuditEvent).where(
            AuditEvent.action == "ANALYSIS_JOB_RETRY_REQUESTED", AuditEvent.resource_id == job_id,
        ))
    assert job is not None and job.status == "QUEUED"
    assert attempt is not None and attempt.status == "RETRY"
    assert scheduled is not None

    class RetryRequested(Exception):
        pass

    class FakeTask:
        request = SimpleNamespace(retries=0)

        def retry(self, **kwargs):
            self.kwargs = kwargs
            raise RetryRequested()

    with SessionLocal() as session:
        job = session.get(AnalysisJob, job_id)
        assert job is not None
        with pytest.raises(RetryRequested):
            _handle_worker_retry(FakeTask(), session, job, "celery:p34", WorkerRetryableError("retry me"))
    with SessionLocal() as session:
        retry_request = session.scalar(select(AuditEvent).where(
            AuditEvent.action == "ANALYSIS_JOB_RETRY_REQUESTED", AuditEvent.resource_id == job_id,
        ))
    assert retry_request is not None
    assert retry_request.metadata_json["max_retries"] == 3

