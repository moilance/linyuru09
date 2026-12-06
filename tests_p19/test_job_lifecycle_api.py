from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p19_lifecycle_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import AnalysisJob, SessionLocal, Snapshot, init_schema, new_id, now_iso, record_audit_event  # noqa: E402


client = TestClient(app)
VIEWER = {"X-User-ID": "p19-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p19-other", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


def test_job_lifecycle_is_project_scoped_and_ordered() -> None:
    init_schema()
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        snapshot = Snapshot(
            id=new_id("snap"), project_id="SYNTHETIC-PROJECT", name="P19 lifecycle", created_by="p19-test",
            created_at=now_iso(), manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="e" * 64,
        )
        session.add(snapshot)
        session.add(AnalysisJob(
            id=job_id, project_id="SYNTHETIC-PROJECT", snapshot_id=snapshot.id, job_type="ml", status="SUCCEEDED",
            idempotency_key="p19-" + uuid.uuid4().hex, parameters_json={"engine_mode": "demo"}, created_by="p19-test", created_at=now_iso(),
        ))
        for action, state in (("ANALYSIS_JOB_DISPATCHED", "QUEUED"), ("ANALYSIS_JOB_RUNNING", "RUNNING"), ("ANALYSIS_JOB_SUCCEEDED", "SUCCEEDED")):
            record_audit_event(
                session, project_id="SYNTHETIC-PROJECT", actor_id="p19-test", actor_role="worker",
                action=action, resource_type="analysis_job", resource_id=job_id, metadata={"state": state},
            )

    response = client.get(f"/api/v1/analysis-jobs/{job_id}/lifecycle", headers=VIEWER)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["current_status"] == "SUCCEEDED"
    assert payload["release_state"] == "LOCKED"
    assert [item["action"] for item in payload["events"]] == [
        "ANALYSIS_JOB_DISPATCHED", "ANALYSIS_JOB_RUNNING", "ANALYSIS_JOB_SUCCEEDED",
    ]
    assert [item["state"] for item in payload["events"]] == ["QUEUED", "RUNNING", "SUCCEEDED"]

    foreign = client.get(f"/api/v1/analysis-jobs/{job_id}/lifecycle", headers=OTHER_PROJECT)
    assert foreign.status_code == 404


def test_job_lifecycle_requires_read_capability() -> None:
    response = client.get(
        "/api/v1/analysis-jobs/job-does-not-matter/lifecycle",
        headers={"X-User-ID": "p19-anonymous", "X-Role": "unknown", "X-Project-ID": "SYNTHETIC-PROJECT"},
    )
    assert response.status_code == 403
