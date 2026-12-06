from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p20_compare_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import AnalysisJob, SessionLocal, Snapshot, init_schema, new_id, now_iso  # noqa: E402


client = TestClient(app)
VIEWER = {"X-User-ID": "p20-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p20-other", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


def create_succeeded_job(*, project_id: str = "SYNTHETIC-PROJECT") -> str:
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        snapshot = Snapshot(
            id=new_id("snap"), project_id=project_id, name="P20 comparison snapshot", created_by="p20-test",
            created_at=now_iso(), manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="f" * 64,
        )
        session.add(snapshot)
        session.add(AnalysisJob(
            id=job_id, project_id=project_id, snapshot_id=snapshot.id, job_type="ml", status="SUCCEEDED",
            idempotency_key="p20-" + uuid.uuid4().hex, parameters_json={"engine_mode": "demo"}, created_by="p20-test", created_at=now_iso(),
            result_json={
                "origin": "SYNTHETIC_ONLY", "scientific_release": False, "prediction_release": False,
                "model_cards": [{"cohort": "synthetic", "tier": "T1"}],
                "metrics": [{"cohort": "synthetic", "partition": "test", "tier": "T1", "brier": 0.12, "auc": 0.81, "origin": "SYNTHETIC_ONLY"}],
                "verification": {"database_integrity": True},
            },
        ))
    return job_id


def test_comparison_is_api_derived_and_locked() -> None:
    init_schema()
    first = create_succeeded_job()
    second = create_succeeded_job()
    response = client.get(f"/api/v1/research-runs/compare?job_ids={first},{second}", headers=VIEWER)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert {run["job_id"] for run in payload["runs"]} == {first, second}
    assert payload["metrics"][0]["brier"] == 0.12
    assert payload["figure"]["data"]
    assert payload["source"] == "verified research output / metrics.csv"
    assert payload["release_state"] == "LOCKED"
    assert payload["scientific_release"] is False
    assert payload["prediction_release"] is False


def test_comparison_rejects_cross_project_or_missing_runs() -> None:
    init_schema()
    foreign = create_succeeded_job(project_id="OTHER-PROJECT")
    response = client.get(f"/api/v1/research-runs/compare?job_ids={foreign}", headers=VIEWER)
    assert response.status_code == 404
    denied = client.get("/api/v1/research-runs/compare", headers={"X-User-ID": "p20-unknown", "X-Role": "unknown", "X-Project-ID": "SYNTHETIC-PROJECT"})
    assert denied.status_code == 403
