from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{Path('/private/tmp') / ('p2_worker_' + uuid.uuid4().hex + '.sqlite3')}")
os.environ.setdefault("P2_OUTPUT_DIR", str(Path('/private/tmp') / ('p2_runs_' + uuid.uuid4().hex)))

from backend.p1.db import AnalysisJob, SessionLocal, Snapshot, as_dict, init_schema, new_id  # noqa: E402
from backend.p1_app import app  # noqa: E402
from backend.p2_worker import run_job_once  # noqa: E402


HEADERS = {"X-User-ID": "analyst-1", "X-Role": "system_admin", "X-Project-ID": "SYNTHETIC-PROJECT"}


@pytest.fixture(scope="module", autouse=True)
def schema() -> None:
    init_schema()


def create_job(*, engine_mode: str) -> str:
    snapshot_id = new_id("snap")
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        session.add(Snapshot(
            id=snapshot_id,
            project_id="SYNTHETIC-PROJECT",
            name="P2 synthetic frozen snapshot",
            created_by="pi-1",
            created_at="2026-12-05T00:00:00+00:00",
            manifest_json={"origin": "SYNTHETIC_ONLY", "observations": 0},
            manifest_sha256="0" * 64,
        ))
        session.add(AnalysisJob(
            id=job_id,
            project_id="SYNTHETIC-PROJECT",
            snapshot_id=snapshot_id,
            job_type="biostatistics",
            status="QUEUED",
            idempotency_key="p2-test-" + uuid.uuid4().hex,
            parameters_json={"engine_mode": engine_mode},
            created_by="analyst-1",
            created_at="2026-12-05T00:00:00+00:00",
        ))
    return job_id


def test_worker_runs_preserved_engine_and_verifies_synthetic_release_lock(tmp_path: Path):
    job_id = create_job(engine_mode="demo")
    result = run_job_once(SessionLocal(), job_id=job_id, output_root=tmp_path / "runs")

    assert result["job"]["status"] == "SUCCEEDED"
    assert result["job"]["result_json"]["origin"] == "SYNTHETIC_ONLY"
    assert result["job"]["result_json"]["scientific_release"] is False
    assert result["job"]["result_json"]["prediction_release"] is False

    artifact_root = tmp_path / "runs" / job_id
    report = artifact_root / "results" / "report.json"
    assert report.is_file()
    verification = result["verification"]
    assert verification["database_integrity"] in {True, "ok"}
    assert verification["max_absolute_probability_reconstruction_error"] < 1e-10

    client = TestClient(app)
    response = client.get(f"/api/v1/analysis-jobs/{job_id}", headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()["research_result_available"] is True
    assert response.json()["scientific_release"] is False

    research = client.get(f"/api/v1/analysis-jobs/{job_id}/research", headers=HEADERS)
    assert research.status_code == 200, research.text
    payload = research.json()
    assert payload["origin"] == "SYNTHETIC_ONLY"
    assert payload["scientific_release"] is False
    assert len(payload["model_cards"]) > 0
    assert len(payload["metrics"]) > 0
    assert payload["figure"]["data"]
    assert payload["source"] == "verified research output / metrics.csv"


def test_worker_rejects_unapproved_engine_mode_without_running_process(tmp_path: Path):
    job_id = create_job(engine_mode="python -c")
    result = run_job_once(SessionLocal(), job_id=job_id, output_root=tmp_path / "runs")

    assert result["job"]["status"] == "FAILED"
    assert "未執行任意研究命令" in result["job"]["error_message"]
    assert not (tmp_path / "runs" / job_id).exists()


def test_worker_returns_no_queued_job_after_terminal_states():
    job_id = create_job(engine_mode="demo")
    with SessionLocal.begin() as session:
        job = session.get(AnalysisJob, job_id)
        assert job is not None
        job.status = "SUCCEEDED"
    result = run_job_once(SessionLocal(), job_id=job_id, output_root=Path("/private/tmp/p2-no-queued-job"))
    assert result["status"] == "NO_QUEUED_JOB"
    assert result["job"] is None
