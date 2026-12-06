from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p29_snapshot_selection_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import Artifact, ImportBatch, Observation, SessionLocal, init_schema, new_id, now_iso  # noqa: E402


client = TestClient(app)
PI = {"X-User-ID": "p29-pi", "X-Role": "pi", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p29-other", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


def create_batch(*, project_id: str = "SYNTHETIC-PROJECT", status: str = "QC_PASS", created_by: str = "p29-importer", add_observation: bool = True) -> tuple[str, str | None]:
    batch_id = new_id("imp")
    artifact_id = new_id("artifact")
    timestamp = now_iso()
    artifact_hash = uuid.uuid4().hex + "0" * 32
    observation_id = new_id("obs") if add_observation else None
    with SessionLocal.begin() as session:
        session.add(Artifact(
            id=artifact_id, project_id=project_id, source_type="manual_file", filename=f"{batch_id}.csv",
            file_type="csv", sha256=artifact_hash, size_bytes=100, storage_path="controlled",
            received_at=timestamp, received_by=created_by, metadata_json={"synthetic": True},
        ))
        session.add(ImportBatch(
            id=batch_id, project_id=project_id, farm_id="SYN-FARM-01", pond_id="SYN-POND-01", cycle_id="SYN-CYCLE-01",
            artifact_id=artifact_id, purpose="monitoring", mapping_version="p29-v1", status=status,
            created_by=created_by, created_at=timestamp, preview_json={}, qc_summary_json={status: 1},
        ))
        if observation_id:
            session.add(Observation(
                id=observation_id, project_id=project_id, farm_id="SYN-FARM-01", pond_id="SYN-POND-01", cycle_id="SYN-CYCLE-01", study_id=None,
                source_id=f"file:{artifact_hash}", source_type="manual_file", artifact_id=artifact_id, import_id=batch_id,
                device_id="SYN-DEVICE-001", event_id=observation_id, sequence_no=1, channel_id="SYN-SAL", variable_code="salinity",
                value=20.0, unit="g/kg", observed_at_utc=timestamp, observed_at_raw=timestamp, offset_minutes=0,
                received_at=timestamp, available_at=timestamp, qc_at=timestamp if status == "QC_PASS" else None,
                qc_status="PASS" if status == "QC_PASS" else "REVIEW", qc_reasons=[], source_row_no=1,
                calibration_version="SYNTHETIC_ONLY", mapping_version="p29-v1", raw_payload={},
                content_hash=uuid.uuid4().hex + "0" * 32, dedupe_key=uuid.uuid4().hex + "0" * 32,
            ))
    return batch_id, observation_id


def test_selection_preview_returns_validated_manifest_and_traceability() -> None:
    init_schema()
    import_id, observation_id = create_batch()
    response = client.post("/api/v1/snapshots/selection-preview", headers=PI, json={"import_ids": [import_id]})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["ready_for_freeze"] is True
    assert {check["code"] for check in payload["checks"] if check["status"] == "PASS"} >= {
        "PROJECT_FARM_SCOPE", "QC_PASS_ONLY", "INDEPENDENT_REVIEW", "OBSERVATION_ROWS", "SOURCE_SHA256",
    }
    assert payload["manifest"]["observation_ids"] == [observation_id]
    assert payload["manifest"]["counts"] == {"imports": 1, "observations": 1, "qc_pass_observations": 1}
    assert payload["manifest"]["sources"][0]["sha256"] == payload["manifest"]["source_sha256"][0]
    assert len(payload["manifest_sha256"]) == 64
    assert payload["release_state"] == "LOCKED"
    assert payload["scientific_release"] is False


def test_selection_preview_blocks_qc_and_rejects_cross_project_scope() -> None:
    init_schema()
    review_id, _ = create_batch(status="QC_REVIEW")
    blocked = client.post("/api/v1/snapshots/selection-preview", headers=PI, json={"import_ids": [review_id]})
    assert blocked.status_code == 200, blocked.text
    blocked_payload = blocked.json()
    assert blocked_payload["ready_for_freeze"] is False
    qc_check = next(check for check in blocked_payload["checks"] if check["code"] == "QC_PASS_ONLY")
    assert qc_check["status"] == "BLOCKED"
    foreign_id, _ = create_batch(project_id="OTHER-PROJECT")
    foreign = client.post("/api/v1/snapshots/selection-preview", headers=PI, json={"import_ids": [foreign_id]})
    assert foreign.status_code == 404


def test_freeze_requires_the_same_manifest_validation_rules() -> None:
    init_schema()
    importer_id, _ = create_batch(created_by="p29-importer")
    response = client.post("/api/v1/snapshots/freeze", headers=PI, json={
        "import_ids": [importer_id], "name": "P29 validated snapshot", "approval_note": "Independent PI review for synthetic fixture.",
    })
    assert response.status_code == 200, response.text
    snapshot = response.json()["snapshot"]
    assert snapshot["manifest_json"]["manifest_schema_version"] == "p29-snapshot-manifest-v1"
    assert snapshot["manifest_json"]["selection_manifest_sha256"]
    assert snapshot["manifest_json"]["origin"] == "SYNTHETIC_ONLY"

