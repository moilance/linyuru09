from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p24_qc_history_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import Artifact, ImportBatch, SessionLocal, init_schema, new_id, now_iso, record_audit_event  # noqa: E402


client = TestClient(app)
VIEWER = {"X-User-ID": "p24-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p24-other", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


def create_batch(*, project_id: str = "SYNTHETIC-PROJECT") -> str:
    batch_id = new_id("imp")
    with SessionLocal.begin() as session:
        artifact_id = new_id("artifact")
        session.add(Artifact(
            id=artifact_id, project_id=project_id, source_type="manual_file", filename="p24-history.csv",
            file_type="csv", sha256=uuid.uuid4().hex + "0" * 32, size_bytes=100, storage_path="controlled",
            received_at=now_iso(), received_by="p24-test", metadata_json={"synthetic": True},
        ))
        session.add(ImportBatch(
            id=batch_id, project_id=project_id, artifact_id=artifact_id, purpose="monitoring", mapping_version="p24-v1",
            status="QC_PASS", created_by="p24-test", created_at=now_iso(), preview_json={}, qc_summary_json={"QC_PASS": 1},
        ))
        record_audit_event(session, project_id=project_id, actor_id="p24-importer", actor_role="importer", action="IMPORT_PREFLIGHTED", resource_type="import_batch", resource_id=batch_id)
        record_audit_event(session, project_id=project_id, actor_id="p24-importer", actor_role="importer", action="IMPORT_SUBMITTED", resource_type="import_batch", resource_id=batch_id, metadata={"status": "QC_PASS"})
        record_audit_event(session, project_id=project_id, actor_id="p24-qc", actor_role="qc_reviewer", action="QC_REVIEW_DECIDED", resource_type="import_batch", resource_id=batch_id, reason="完成來源與範圍檢查。", metadata={"decision": "PASS", "previous_status": "QC_REVIEW", "new_status": "QC_PASS"})
    return batch_id


def test_qc_history_is_project_scoped_and_ordered() -> None:
    init_schema()
    batch_id = create_batch()
    response = client.get(f"/api/v1/imports/{batch_id}/qc-history", headers=VIEWER)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["current_status"] == "QC_PASS"
    assert [event["action"] for event in payload["events"]] == ["IMPORT_PREFLIGHTED", "IMPORT_SUBMITTED", "QC_REVIEW_DECIDED"]
    assert payload["scope"] == "SYNTHETIC-PROJECT"
    assert payload["release_state"] == "LOCKED"
    assert payload["scientific_release"] is False
    assert payload["prediction_release"] is False
    assert all("raw_payload" not in event for event in payload["events"])


def test_qc_history_rejects_cross_project_access() -> None:
    init_schema()
    batch_id = create_batch(project_id="OTHER-PROJECT")
    response = client.get(f"/api/v1/imports/{batch_id}/qc-history", headers=OTHER_PROJECT)
    assert response.status_code == 200
    response = client.get(f"/api/v1/imports/{batch_id}/qc-history", headers=VIEWER)
    assert response.status_code == 404
