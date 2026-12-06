from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p23_qc_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import Artifact, AuditEvent, ImportBatch, SessionLocal, init_schema, new_id, now_iso  # noqa: E402


client = TestClient(app)
QC = {"X-User-ID": "p23-qc", "X-Role": "qc_reviewer", "X-Project-ID": "SYNTHETIC-PROJECT"}
VIEWER = {"X-User-ID": "p23-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}
ADMIN = {"X-User-ID": "p23-admin", "X-Role": "system_admin", "X-Project-ID": "SYNTHETIC-PROJECT"}


def create_review_batch(*, project_id: str = "SYNTHETIC-PROJECT") -> str:
    batch_id = new_id("imp")
    with SessionLocal.begin() as session:
        artifact_id = new_id("artifact")
        session.add(Artifact(
            id=artifact_id,
            project_id=project_id,
            source_type="manual_file",
            filename="p23-synthetic.csv",
            file_type="csv",
            sha256=uuid.uuid4().hex + "0" * 32,
            size_bytes=123,
            storage_path="controlled",
            received_at=now_iso(),
            received_by="p23-test",
            metadata_json={"synthetic": True},
        ))
        session.add(ImportBatch(
            id=batch_id,
            project_id=project_id,
            artifact_id=artifact_id,
            purpose="monitoring",
            mapping_version="p23-v1",
            status="QC_REVIEW",
            created_by="p23-test",
            created_at=now_iso(),
            preview_json={},
            qc_summary_json={"ambiguous": 1},
        ))
    return batch_id


def test_qc_reviewer_can_decide_once_and_audit_is_recorded() -> None:
    init_schema()
    batch_id = create_review_batch()
    response = client.post(
        f"/api/v1/imports/{batch_id}/qc-review",
        headers=QC,
        json={"decision": "PASS", "reason": "欄位範圍、時間序列與原始來源雜湊均已完成檢查。"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["import"]["status"] == "QC_PASS"
    assert payload["decision"]["decision"] == "PASS"
    assert payload["release_state"] == "LOCKED"
    assert payload["scientific_release"] is False
    assert payload["prediction_release"] is False

    repeated = client.post(
        f"/api/v1/imports/{batch_id}/qc-review",
        headers=QC,
        json={"decision": "REJECT", "reason": "不應重複覆寫既有 QC 決策。"},
    )
    assert repeated.status_code == 409

    audit = client.get("/api/v1/audit-events?action=QC_REVIEW_DECIDED", headers=ADMIN)
    assert audit.status_code == 200, audit.text
    event = next(item for item in audit.json()["events"] if item["resource_id"] == batch_id)
    assert event["metadata_json"] == {"decision": "PASS", "previous_status": "QC_REVIEW", "new_status": "QC_PASS"}


def test_qc_review_enforces_role_and_project_scope() -> None:
    init_schema()
    own_batch = create_review_batch()
    forbidden = client.post(
        f"/api/v1/imports/{own_batch}/qc-review",
        headers=VIEWER,
        json={"decision": "PASS", "reason": "viewer 不應該可以建立 QC 決策。"},
    )
    assert forbidden.status_code == 403

    foreign_batch = create_review_batch(project_id="OTHER-PROJECT")
    cross_project = client.post(
        f"/api/v1/imports/{foreign_batch}/qc-review",
        headers=QC,
        json={"decision": "PASS", "reason": "跨 project 批次不應該可以被目前 scope 修改。"},
    )
    assert cross_project.status_code == 404


def test_qc_review_requires_a_meaningful_reason() -> None:
    init_schema()
    batch_id = create_review_batch()
    response = client.post(
        f"/api/v1/imports/{batch_id}/qc-review",
        headers=QC,
        json={"decision": "REJECT", "reason": "太短"},
    )
    assert response.status_code == 422
