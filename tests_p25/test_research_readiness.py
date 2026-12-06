from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p25_readiness_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import Artifact, ImportBatch, SessionLocal, init_schema, new_id, now_iso  # noqa: E402


client = TestClient(app)
VIEWER = {"X-User-ID": "p25-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p25-other", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


def create_batch(*, project_id: str = "SYNTHETIC-PROJECT", status: str = "QC_PASS") -> str:
    batch_id = new_id("imp")
    with SessionLocal.begin() as session:
        artifact_id = new_id("artifact")
        session.add(Artifact(
            id=artifact_id, project_id=project_id, source_type="manual_file", filename="p25-synthetic.csv",
            file_type="csv", sha256=uuid.uuid4().hex + "0" * 32, size_bytes=100, storage_path="controlled",
            received_at=now_iso(), received_by="p25-test", metadata_json={"synthetic": True},
        ))
        session.add(ImportBatch(
            id=batch_id, project_id=project_id, artifact_id=artifact_id, purpose="monitoring", mapping_version="p25-v1",
            status=status, created_by="p25-test", created_at=now_iso(), preview_json={}, qc_summary_json={status: 1},
        ))
    return batch_id


def test_readiness_blocks_pending_qc_and_exposes_eligible_ids() -> None:
    init_schema()
    before = client.get("/api/v1/research-readiness", headers=VIEWER)
    assert before.status_code == 200, before.text
    baseline = before.json()
    pass_id = create_batch(status="QC_PASS")
    review_id = create_batch(status="QC_REVIEW")
    response = client.get("/api/v1/research-readiness", headers=VIEWER)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["ready_for_snapshot"] is False
    assert pass_id in payload["eligible_import_ids"]
    assert review_id not in payload["eligible_import_ids"]
    assert payload["counts"]["QC_PASS"] == baseline["counts"]["QC_PASS"] + 1
    assert payload["counts"]["QC_REVIEW"] == baseline["counts"]["QC_REVIEW"] + 1
    assert any(item["code"] == "QC_REVIEW_PENDING" for item in payload["blocked_reasons"])
    assert payload["release_state"] == "LOCKED"
    assert payload["scientific_release"] is False


def test_readiness_is_project_scoped() -> None:
    init_schema()
    before = client.get("/api/v1/research-readiness", headers=VIEWER)
    before_other = client.get("/api/v1/research-readiness", headers=OTHER_PROJECT)
    assert before.status_code == 200, before.text
    assert before_other.status_code == 200, before_other.text
    foreign_id = create_batch(project_id="OTHER-PROJECT", status="QC_PASS")
    response = client.get("/api/v1/research-readiness", headers=VIEWER)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["counts"] == before.json()["counts"]
    assert payload["eligible_import_ids"] == before.json()["eligible_import_ids"]

    other = client.get("/api/v1/research-readiness", headers=OTHER_PROJECT)
    assert other.status_code == 200
    assert other.json()["counts"]["QC_PASS"] == before_other.json()["counts"]["QC_PASS"] + 1
    assert foreign_id in other.json()["eligible_import_ids"]
