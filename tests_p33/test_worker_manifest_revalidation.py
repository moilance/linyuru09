from __future__ import annotations

import os
import uuid
from pathlib import Path

from sqlalchemy import select


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p33_worker_manifest_{uuid.uuid4().hex}.sqlite3")
os.environ.setdefault("P2_OUTPUT_DIR", str(Path("/private/tmp") / f"p33_runs_{uuid.uuid4().hex}"))

from backend.p1.app import app  # noqa: E402
from backend.p1.db import AnalysisJob, AuditEvent, Notification, SessionLocal, Snapshot, init_schema  # noqa: E402
from backend.p2_worker import run_job_once  # noqa: E402
from tests_p30.test_snapshot_manifest_verification import freeze_one  # noqa: E402


from fastapi.testclient import TestClient  # noqa: E402


client = TestClient(app)
ANALYST = {"X-User-ID": "p33-analyst", "X-Role": "analyst", "X-Project-ID": "SYNTHETIC-PROJECT"}


def queue_job(snapshot_id: str) -> str:
    response = client.post("/api/v1/analysis-jobs", headers=ANALYST, json={
        "snapshot_id": snapshot_id, "job_type": "biostatistics", "idempotency_key": f"p33-{uuid.uuid4().hex}",
        "parameters": {"engine_mode": "demo"},
    })
    assert response.status_code == 202, response.text
    return response.json()["job"]["id"]


def test_worker_revalidates_after_queue_and_blocks_tampered_snapshot(tmp_path: Path) -> None:
    init_schema()
    snapshot_id = freeze_one()
    job_id = queue_job(snapshot_id)

    with SessionLocal.begin() as session:
        snapshot = session.get(Snapshot, snapshot_id)
        assert snapshot is not None
        tampered = dict(snapshot.manifest_json)
        tampered["counts"] = {**tampered["counts"], "observations": 999}
        snapshot.manifest_json = tampered

    result = run_job_once(SessionLocal(), job_id=job_id, output_root=tmp_path / "runs", worker_id="p33-worker")
    assert result["status"] == "BLOCKED_MANIFEST_INTEGRITY"
    assert result["job"]["status"] == "FAILED"
    assert "MANIFEST_HASH" in result["job"]["error_message"]
    assert not (tmp_path / "runs" / job_id).exists()

    with SessionLocal() as session:
        actions = list(session.scalars(select(AuditEvent.action).where(AuditEvent.resource_id.in_([snapshot_id, job_id]))))
        notification = session.scalar(select(Notification).where(Notification.job_id == job_id, Notification.kind == "JOB_FAILED"))
    assert "ANALYSIS_JOB_BLOCKED_WORKER_MANIFEST_INTEGRITY" in actions
    assert "ANALYSIS_JOB_FAILED" in actions
    assert notification is not None


def test_worker_records_manifest_pass_before_running_engine(tmp_path: Path) -> None:
    init_schema()
    snapshot_id = freeze_one()
    job_id = queue_job(snapshot_id)
    result = run_job_once(SessionLocal(), job_id=job_id, output_root=tmp_path / "runs", worker_id="p33-worker-pass")
    assert result["job"]["status"] == "SUCCEEDED"
    assert result["manifest_verification"]["verification_status"] == "PASS"
    with SessionLocal() as session:
        actions = list(session.scalars(select(AuditEvent.action).where(AuditEvent.resource_id.in_([snapshot_id, job_id]))))
    assert "SNAPSHOT_MANIFEST_REVALIDATED_BEFORE_EXECUTION" in actions

