from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{Path('/private/tmp') / ('p6_notifications_' + uuid.uuid4().hex + '.sqlite3')}")

from backend.p1.db import AnalysisJob, Notification, SessionLocal, Snapshot, create_notification, init_schema, new_id  # noqa: E402
from backend.p1_app import app  # noqa: E402
from backend.p2_worker import run_job_once  # noqa: E402


HEADERS = {"X-User-ID": "analyst-1", "X-Role": "analyst", "X-Project-ID": "SYNTHETIC-PROJECT"}


@pytest.fixture(scope="module", autouse=True)
def schema() -> None:
    init_schema()


def add_job(*, engine_mode: str = "demo") -> str:
    snapshot_id = new_id("snap")
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        session.add(Snapshot(
            id=snapshot_id,
            project_id="SYNTHETIC-PROJECT",
            name="P6 notification snapshot",
            created_by="pi-1",
            created_at="2026-12-05T00:00:00+00:00",
            manifest_json={"origin": "SYNTHETIC_ONLY"},
            manifest_sha256="1" * 64,
        ))
        session.add(AnalysisJob(
            id=job_id,
            project_id="SYNTHETIC-PROJECT",
            snapshot_id=snapshot_id,
            job_type="biostatistics",
            status="QUEUED",
            idempotency_key="p6-test-" + uuid.uuid4().hex,
            parameters_json={"engine_mode": engine_mode},
            created_by="analyst-1",
            created_at="2026-12-05T00:00:00+00:00",
        ))
    return job_id


def test_notification_center_is_project_scoped_and_supports_read_state():
    job_id = add_job(engine_mode="synthetic_demo")
    with SessionLocal.begin() as session:
        note = create_notification(
            session,
            project_id="SYNTHETIC-PROJECT",
            job_id=job_id,
            kind="JOB_ACCEPTED",
            title="研究工作已受理",
            message="工作已寫入佇列，等待背景程序處理。",
            payload={"job_status": "QUEUED", "release_state": "LOCKED"},
        )
        notification_id = note.id

    with TestClient(app) as client:
        response = client.get("/api/v1/notifications", headers=HEADERS)
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["scope"] == "SYNTHETIC-PROJECT"
        assert payload["source"] == "database notification center"
        assert any(item["id"] == notification_id for item in payload["notifications"])
        assert payload["unread_count"] >= 1

        marked = client.post(f"/api/v1/notifications/{notification_id}/read", headers=HEADERS)
        assert marked.status_code == 200, marked.text
        assert marked.json()["notification"]["status"] == "READ"

        unread = client.get("/api/v1/notifications?unread_only=true", headers=HEADERS)
        assert unread.status_code == 200, unread.text
        assert all(item["id"] != notification_id for item in unread.json()["notifications"])

        foreign = client.post(f"/api/v1/notifications/{notification_id}/read", headers={**HEADERS, "X-Project-ID": "OTHER-PROJECT"})
        assert foreign.status_code == 404


def test_worker_creates_locked_draft_ready_notification(tmp_path: Path):
    job_id = add_job()
    result = run_job_once(SessionLocal(), job_id=job_id, output_root=tmp_path / "runs")
    assert result["job"]["status"] == "SUCCEEDED"

    with SessionLocal() as session:
        note = session.scalar(
            select(Notification).where(
                Notification.job_id == job_id,
                Notification.kind == "JOB_DRAFT_READY",
            )
        )
        assert note is not None
        assert note.title == "可供檢查的研究草稿"
        assert note.payload_json["origin"] == "SYNTHETIC_ONLY"
        assert note.payload_json["release_state"] == "LOCKED"


def test_worker_failure_creates_non_publishable_notification(tmp_path: Path):
    job_id = add_job(engine_mode="not-allowlisted")
    result = run_job_once(SessionLocal(), job_id=job_id, output_root=tmp_path / "runs")
    assert result["job"]["status"] == "FAILED"

    with SessionLocal() as session:
        note = session.scalar(
            select(Notification).where(
                Notification.job_id == job_id,
                Notification.kind == "JOB_FAILED",
            )
        )
        assert note is not None
        assert note.payload_json["research_state"] == "VERIFICATION_FAILED"
        assert note.payload_json["release_state"] == "LOCKED"
