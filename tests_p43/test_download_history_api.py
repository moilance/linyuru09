from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p43_download_history_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import AnalysisJob, SessionLocal, Snapshot, init_schema, new_id, now_iso, record_audit_event  # noqa: E402


client = TestClient(app)
ANALYST = {"X-User-ID": "p43-analyst", "X-Role": "analyst", "X-Project-ID": "SYNTHETIC-PROJECT"}
VIEWER = {"X-User-ID": "p43-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p43-other", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


def create_job(*, project_id: str = "SYNTHETIC-PROJECT") -> str:
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        snapshot = Snapshot(
            id=new_id("snap"), project_id=project_id, name="P43 download audit", created_by="p43-test", created_at=now_iso(),
            manifest_json={"origin": "SYNTHETIC_ONLY", "import_ids": [], "observation_ids": [], "counts": {"observations": 0}}, manifest_sha256="4" * 64,
        )
        session.add(snapshot)
        session.add(AnalysisJob(
            id=job_id, project_id=project_id, snapshot_id=snapshot.id, job_type="ml", status="SUCCEEDED",
            idempotency_key="p43-" + uuid.uuid4().hex, parameters_json={"engine_mode": "demo"}, created_by="p43-test", created_at=now_iso(),
            result_json={
                "origin": "SYNTHETIC_ONLY", "scientific_release": False, "prediction_release": False,
                "artifact_root": "storage/p2_runs/p43", "engine_entrypoint": "integrated.py demo",
                "report": {"trajectory_status": "SYNTHETIC"}, "model_cards": [{"cohort": "synthetic"}],
                "metrics": [{"cohort": "synthetic", "partition": "test", "tier": "T1", "brier": 0.1}],
                "verification": {"database_integrity": True},
            },
        ))
        record_audit_event(
            session, project_id=project_id, actor_id="p43-worker", actor_role="worker",
            action="ANALYSIS_JOB_SUCCEEDED", resource_type="analysis_job", resource_id=job_id,
        )
    return job_id


def test_download_history_is_redacted_project_scoped_and_readable() -> None:
    init_schema()
    job_id = create_job()
    empty = client.get(f"/api/v1/analysis-jobs/{job_id}/download-history", headers=VIEWER)
    assert empty.status_code == 200
    assert empty.json()["events"] == []

    export = client.get(f"/api/v1/analysis-jobs/{job_id}/exports.json", headers=ANALYST)
    assert export.status_code == 200, export.text
    history = client.get(f"/api/v1/analysis-jobs/{job_id}/download-history", headers=VIEWER)
    assert history.status_code == 200
    payload = history.json()
    assert payload["release_state"] == "LOCKED"
    assert payload["events"][0]["format"] == "JSON"
    assert payload["events"][0]["actor_role"] == "analyst"
    assert "raw_payload" not in history.text


def test_download_history_rejects_cross_project_and_missing_read_capability() -> None:
    init_schema()
    foreign = create_job(project_id="OTHER-PROJECT")
    assert client.get(f"/api/v1/analysis-jobs/{foreign}/download-history", headers=ANALYST).status_code == 404
    assert client.get(
        f"/api/v1/analysis-jobs/{foreign}/download-history",
        headers={"X-User-ID": "p43-unknown", "X-Role": "unknown", "X-Project-ID": "OTHER-PROJECT"},
    ).status_code == 403
    assert client.get(f"/api/v1/analysis-jobs/{foreign}/download-history", headers=OTHER_PROJECT).status_code == 200
