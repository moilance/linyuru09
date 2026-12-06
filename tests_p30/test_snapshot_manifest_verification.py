from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p30_snapshot_integrity_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import Artifact, ImportBatch, Observation, SessionLocal, Snapshot, init_schema, new_id, now_iso  # noqa: E402


client = TestClient(app)
PI = {"X-User-ID": "p30-pi", "X-Role": "pi", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p30-other", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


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
            received_at=timestamp, received_by="p30-importer", metadata_json={"synthetic": True},
        ))
        session.add(ImportBatch(
            id=batch_id, project_id="SYNTHETIC-PROJECT", farm_id="SYN-FARM-01", pond_id="SYN-POND-01", cycle_id="SYN-CYCLE-01",
            artifact_id=artifact_id, purpose="monitoring", mapping_version="p30-v1", status="QC_PASS",
            created_by="p30-importer", created_at=timestamp, preview_json={}, qc_summary_json={"PASS": 1},
        ))
        session.add(Observation(
            id=observation_id, project_id="SYNTHETIC-PROJECT", farm_id="SYN-FARM-01", pond_id="SYN-POND-01", cycle_id="SYN-CYCLE-01", study_id=None,
            source_id=f"file:{artifact_hash}", source_type="manual_file", artifact_id=artifact_id, import_id=batch_id,
            device_id="SYN-DEVICE-001", event_id=observation_id, sequence_no=1, channel_id="SYN-SAL", variable_code="salinity",
            value=20.0, unit="g/kg", observed_at_utc=timestamp, observed_at_raw=timestamp, offset_minutes=0,
            received_at=timestamp, available_at=timestamp, qc_at=timestamp, qc_status="PASS", qc_reasons=[], source_row_no=1,
            calibration_version="SYNTHETIC_ONLY", mapping_version="p30-v1", raw_payload={},
            content_hash=uuid.uuid4().hex + "0" * 32, dedupe_key=uuid.uuid4().hex + "0" * 32,
        ))
    return batch_id


def freeze_one() -> str:
    batch_id = create_qc_pass_batch()
    response = client.post("/api/v1/snapshots/freeze", headers=PI, json={
        "import_ids": [batch_id], "name": "P30 integrity snapshot", "approval_note": "Independent PI review for synthetic integrity fixture.",
    })
    assert response.status_code == 200, response.text
    return response.json()["snapshot"]["id"]


def test_persisted_manifest_reverification_passes_and_is_project_scoped() -> None:
    init_schema()
    snapshot_id = freeze_one()
    response = client.get(f"/api/v1/snapshots/{snapshot_id}/manifest-verification", headers=PI)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["verification_status"] == "PASS"
    assert payload["ready_for_research"] is True
    assert payload["manifest_sha256"] == payload["recomputed_manifest_sha256"]
    assert all(check["status"] == "PASS" for check in payload["checks"])
    assert payload["source_rows"][0]["hash_match"] is True
    assert payload["release_state"] == "LOCKED"
    assert client.get(f"/api/v1/snapshots/{snapshot_id}/manifest-verification", headers=OTHER_PROJECT).status_code == 404


def test_manifest_reverification_blocks_tampering() -> None:
    init_schema()
    snapshot_id = freeze_one()
    with SessionLocal.begin() as session:
        snapshot = session.get(Snapshot, snapshot_id)
        assert snapshot is not None
        tampered = dict(snapshot.manifest_json)
        tampered["counts"] = {**tampered["counts"], "observations": 999}
        snapshot.manifest_json = tampered
    response = client.get(f"/api/v1/snapshots/{snapshot_id}/manifest-verification", headers=PI)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["verification_status"] == "BLOCKED"
    assert payload["ready_for_research"] is False
    assert next(check for check in payload["checks"] if check["code"] == "MANIFEST_HASH")["status"] == "BLOCKED"
    assert next(check for check in payload["checks"] if check["code"] == "OBSERVATION_COUNT")["status"] == "BLOCKED"

