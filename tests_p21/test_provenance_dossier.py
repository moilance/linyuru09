from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p21_provenance_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import AnalysisJob, Artifact, ImportBatch, SessionLocal, Snapshot, init_schema, new_id, now_iso, record_audit_event  # noqa: E402


client = TestClient(app)
VIEWER = {"X-User-ID": "p21-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p21-other", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


def create_job(*, project_id: str = "SYNTHETIC-PROJECT") -> tuple[str, str]:
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        artifact = Artifact(
            id=new_id("artifact"), project_id=project_id, source_type="manual_file", filename="p21-synthetic.csv",
            file_type="csv", sha256="1" * 64, size_bytes=123, storage_path="controlled", received_at=now_iso(), received_by="p21-test", metadata_json={"synthetic": True},
        )
        batch = ImportBatch(
            id=new_id("imp"), project_id=project_id, artifact_id=artifact.id, purpose="monitoring", mapping_version="p21-v1",
            status="QC_PASS", created_by="p21-test", created_at=now_iso(), preview_json={}, qc_summary_json={"QC_PASS": 1},
        )
        snapshot = Snapshot(
            id=new_id("snap"), project_id=project_id, name="P21 snapshot", created_by="p21-test", created_at=now_iso(),
            manifest_json={"origin": "SYNTHETIC_ONLY", "import_ids": [batch.id], "observation_ids": ["obs-p21"], "counts": {"observations": 1}}, manifest_sha256="2" * 64,
        )
        session.add_all([artifact, batch, snapshot])
        session.add(AnalysisJob(
            id=job_id, project_id=project_id, snapshot_id=snapshot.id, job_type="biostatistics", status="SUCCEEDED",
            idempotency_key="p21-" + uuid.uuid4().hex, parameters_json={"engine_mode": "demo"}, created_by="p21-test", created_at=now_iso(),
            result_json={
                "origin": "SYNTHETIC_ONLY", "scientific_release": False, "prediction_release": False,
                "artifact_root": "storage/p2_runs/p21", "engine_entrypoint": "integrated.py demo",
                "metrics": [{"cohort": "synthetic", "partition": "test", "tier": "T1", "brier": 0.2}],
                "model_cards": [{"cohort": "synthetic"}], "verification": {"database_integrity": True},
            },
        ))
        record_audit_event(session, project_id=project_id, actor_id="p21-worker", actor_role="worker", action="ANALYSIS_JOB_SUCCEEDED", resource_type="analysis_job", resource_id=job_id)
        return job_id, snapshot.id


def test_provenance_returns_redacted_reproducibility_chain() -> None:
    init_schema()
    job_id, snapshot_id = create_job()
    response = client.get(f"/api/v1/analysis-jobs/{job_id}/provenance", headers=VIEWER)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["snapshot"]["id"] == snapshot_id
    assert payload["snapshot"]["manifest_sha256"] == "2" * 64
    assert payload["sources"][0]["filename"] == "p21-synthetic.csv"
    assert payload["sources"][0]["sha256"] == "1" * 64
    assert payload["output"]["verification_status"] == "VERIFIED"
    assert payload["lifecycle"]["event_count"] == 1
    assert payload["release_state"] == "LOCKED"
    assert "raw_payload" not in payload


def test_provenance_rejects_cross_project_access() -> None:
    init_schema()
    foreign, _snapshot = create_job(project_id="OTHER-PROJECT")
    response = client.get(f"/api/v1/analysis-jobs/{foreign}/provenance", headers=OTHER_PROJECT)
    assert response.status_code == 200
    own_project_response = client.get(f"/api/v1/analysis-jobs/{foreign}/provenance", headers=VIEWER)
    assert own_project_response.status_code == 404
