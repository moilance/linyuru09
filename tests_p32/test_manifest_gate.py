from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p32_manifest_gate_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import AnalysisJob, Artifact, AuditEvent, ImportBatch, Observation, SessionLocal, Snapshot, init_schema, new_id, now_iso  # noqa: E402


client = TestClient(app)
PI = {"X-User-ID": "p32-pi", "X-Role": "pi", "X-Project-ID": "SYNTHETIC-PROJECT"}
ANALYST = {"X-User-ID": "p32-analyst", "X-Role": "analyst", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p32-other", "X-Role": "analyst", "X-Project-ID": "OTHER-PROJECT"}


def create_qc_pass_batch() -> str:
    batch_id = new_id("imp")
    artifact_id = new_id("artifact")
    observation_id = new_id("obs")
    timestamp = now_iso()
    artifact_hash = uuid.uuid4().hex + "0" * 32
    with SessionLocal.begin() as session:
        session.add(Artifact(
            id=artifact_id, project_id="SYNTHETIC-PROJECT", source_type="manual_file", filename=f"{batch_id}.csv",
            file_type="csv", sha256=artifact_hash, size_bytes=120, storage_path="controlled",
            received_at=timestamp, received_by="p32-importer", metadata_json={"synthetic": True},
        ))
        session.add(ImportBatch(
            id=batch_id, project_id="SYNTHETIC-PROJECT", farm_id="SYN-FARM-01", pond_id="SYN-POND-01", cycle_id="SYN-CYCLE-01",
            artifact_id=artifact_id, purpose="monitoring", mapping_version="p32-v1", status="QC_PASS",
            created_by="p32-importer", created_at=timestamp, preview_json={}, qc_summary_json={"PASS": 1},
        ))
        session.add(Observation(
            id=observation_id, project_id="SYNTHETIC-PROJECT", farm_id="SYN-FARM-01", pond_id="SYN-POND-01", cycle_id="SYN-CYCLE-01", study_id=None,
            source_id=f"file:{artifact_hash}", source_type="manual_file", artifact_id=artifact_id, import_id=batch_id,
            device_id="SYN-DEVICE-001", event_id=observation_id, sequence_no=1, channel_id="SYN-SAL", variable_code="salinity",
            value=20.0, unit="g/kg", observed_at_utc=timestamp, observed_at_raw=timestamp, offset_minutes=0,
            received_at=timestamp, available_at=timestamp, qc_at=timestamp, qc_status="PASS", qc_reasons=[], source_row_no=1,
            calibration_version="SYNTHETIC_ONLY", mapping_version="p32-v1", raw_payload={},
            content_hash=uuid.uuid4().hex + "0" * 32, dedupe_key=uuid.uuid4().hex + "0" * 32,
        ))
    return batch_id


def freeze_one() -> str:
    batch_id = create_qc_pass_batch()
    response = client.post("/api/v1/snapshots/freeze", headers=PI, json={
        "import_ids": [batch_id], "name": "P32 manifest gate snapshot", "approval_note": "Independent PI review for synthetic gate fixture.",
    })
    assert response.status_code == 200, response.text
    return response.json()["snapshot"]["id"]


def test_manifest_pass_is_required_before_job_creation_and_audited() -> None:
    init_schema()
    snapshot_id = freeze_one()
    response = client.post("/api/v1/analysis-jobs", headers=ANALYST, json={
        "snapshot_id": snapshot_id, "job_type": "biostatistics", "idempotency_key": f"p32-pass-{uuid.uuid4().hex}",
        "parameters": {"engine_mode": "fixture"},
    })
    assert response.status_code == 202, response.text
    job_id = response.json()["job"]["id"]
    with SessionLocal() as session:
        actions = list(session.scalars(select(AuditEvent.action).where(AuditEvent.resource_id.in_([snapshot_id, job_id]))))
    assert "SNAPSHOT_MANIFEST_VERIFIED_FOR_ANALYSIS" in actions
    assert "ANALYSIS_JOB_CREATED" in actions


def test_manifest_tampering_blocks_job_and_records_audit_event() -> None:
    init_schema()
    snapshot_id = freeze_one()
    with SessionLocal.begin() as session:
        snapshot = session.get(Snapshot, snapshot_id)
        assert snapshot is not None
        tampered = dict(snapshot.manifest_json)
        tampered["counts"] = {**tampered["counts"], "observations": 999}
        snapshot.manifest_json = tampered

    idempotency_key = f"p32-blocked-{uuid.uuid4().hex}"
    response = client.post("/api/v1/analysis-jobs", headers=ANALYST, json={
        "snapshot_id": snapshot_id, "job_type": "biostatistics", "idempotency_key": idempotency_key,
        "parameters": {"engine_mode": "fixture"},
    })
    assert response.status_code == 409, response.text
    payload = response.json()["detail"]
    assert payload["verification_status"] == "BLOCKED"
    assert "MANIFEST_HASH" in payload["blocking_codes"]
    with SessionLocal() as session:
        job = session.scalar(select(AnalysisJob).where(AnalysisJob.idempotency_key == idempotency_key))
        event = session.scalar(select(AuditEvent).where(
            AuditEvent.action == "ANALYSIS_JOB_BLOCKED_MANIFEST_INTEGRITY",
            AuditEvent.resource_id == snapshot_id,
        ))
    assert job is None
    assert event is not None
    assert "MANIFEST_HASH" in event.metadata_json["blocking_codes"]


def test_cross_project_snapshot_is_not_revealed_or_gated() -> None:
    init_schema()
    snapshot_id = freeze_one()
    response = client.post("/api/v1/analysis-jobs", headers=OTHER_PROJECT, json={
        "snapshot_id": snapshot_id, "job_type": "biostatistics", "idempotency_key": f"p32-cross-{uuid.uuid4().hex}",
        "parameters": {"engine_mode": "fixture"},
    })
    assert response.status_code == 404

