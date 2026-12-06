from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p22_export_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import AnalysisJob, SessionLocal, Snapshot, init_schema, new_id, now_iso, record_audit_event  # noqa: E402


client = TestClient(app)
ANALYST = {"X-User-ID": "p22-analyst", "X-Role": "analyst", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p22-other", "X-Role": "analyst", "X-Project-ID": "OTHER-PROJECT"}


def create_job(*, project_id: str = "SYNTHETIC-PROJECT") -> str:
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        snapshot = Snapshot(
            id=new_id("snap"), project_id=project_id, name="P22 export snapshot", created_by="p22-test", created_at=now_iso(),
            manifest_json={"origin": "SYNTHETIC_ONLY", "import_ids": [], "observation_ids": [], "counts": {"observations": 0}}, manifest_sha256="3" * 64,
        )
        session.add(snapshot)
        session.add(AnalysisJob(
            id=job_id, project_id=project_id, snapshot_id=snapshot.id, job_type="ml", status="SUCCEEDED",
            idempotency_key="p22-" + uuid.uuid4().hex, parameters_json={"engine_mode": "demo"}, created_by="p22-test", created_at=now_iso(),
            result_json={
                "origin": "SYNTHETIC_ONLY", "scientific_release": False, "prediction_release": False,
                "artifact_root": "storage/p2_runs/p22", "engine_entrypoint": "integrated.py demo",
                "report": {"trajectory_status": "SYNTHETIC"}, "model_cards": [{"cohort": "synthetic"}],
                "metrics": [{"cohort": "synthetic", "partition": "test", "tier": "T1", "brier": 0.1}],
                "verification": {"database_integrity": True},
            },
        ))
        record_audit_event(session, project_id=project_id, actor_id="p22-worker", actor_role="worker", action="ANALYSIS_JOB_SUCCEEDED", resource_type="analysis_job", resource_id=job_id)
    return job_id


def test_json_dossier_export_is_redacted_and_audited() -> None:
    init_schema()
    job_id = create_job()
    response = client.get(f"/api/v1/analysis-jobs/{job_id}/exports.json", headers=ANALYST)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert f"research-dossier-{job_id}.json" in response.headers["content-disposition"]
    payload = response.json()
    assert payload["schema_version"] == "p22-research-dossier-v1"
    assert payload["research_output"]["metrics"][0]["brier"] == 0.1
    assert payload["release_state"] == "LOCKED"
    assert payload["scientific_release"] is False
    assert "raw_payload" not in response.text

    audit = client.get("/api/v1/audit-events?resource_type=analysis_job", headers={**ANALYST, "X-Role": "system_admin"})
    assert any(event["resource_id"] == job_id and event["metadata_json"]["format"] == "json" for event in audit.json()["events"])


def test_json_dossier_export_rejects_cross_project_job() -> None:
    init_schema()
    foreign = create_job(project_id="OTHER-PROJECT")
    response = client.get(f"/api/v1/analysis-jobs/{foreign}/exports.json", headers=OTHER_PROJECT)
    assert response.status_code == 200
    own_project_response = client.get(f"/api/v1/analysis-jobs/{foreign}/exports.json", headers=ANALYST)
    assert own_project_response.status_code == 404
