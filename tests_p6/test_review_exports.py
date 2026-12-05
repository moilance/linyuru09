import os
import uuid

os.environ["SYNTHETIC_MODE"] = "true"
os.environ["AUTH_MODE"] = "synthetic_headers"
os.environ["DATABASE_URL"] = f"sqlite:////private/tmp/p6_2_review_{uuid.uuid4().hex}.db"

from fastapi.testclient import TestClient

from backend.p1.app import app
from backend.p1.db import AnalysisJob, SessionLocal, Snapshot, init_schema, new_id, now_iso


ANALYST = {"X-User-ID": "analyst-1", "X-Role": "analyst", "X-Project-ID": "SYNTHETIC-PROJECT"}
PI = {"X-User-ID": "pi-1", "X-Role": "pi", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "other-1", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


def _result() -> dict:
    return {
        "origin": "SYNTHETIC_ONLY",
        "scientific_release": False,
        "prediction_release": False,
        "artifact_root": "storage/p2_runs/job_fixture",
        "engine_entrypoint": "integrated.py demo",
        "report": {"field_windows": 2, "lab_development_tanks": 4, "lab_validation_tanks": 3, "model_comparisons": 4},
        "model_cards": [{"cohort": "synthetic", "tier": "A", "model_type": "logistic_regression", "train_n": 24}],
        "metrics": [{"cohort": "synthetic", "partition": "test", "tier": "A", "n": 12, "events": 4, "brier": 0.12, "auc": 0.8, "ap": 0.4, "log_loss": 0.3, "origin": "SYNTHETIC_ONLY"}],
        "verification": {"database_integrity": True, "checked_output_files": 5},
    }


def _succeeded_job(*, created_by: str = "analyst-1") -> str:
    with SessionLocal.begin() as session:
        snapshot = Snapshot(
            id=new_id("snapshot"), project_id="SYNTHETIC-PROJECT", name="P6.2 fixture",
            created_by=created_by, created_at=now_iso(), status="FROZEN", manifest_json={}, manifest_sha256="a" * 64,
        )
        job = AnalysisJob(
            id=new_id("job"), project_id="SYNTHETIC-PROJECT", snapshot_id=snapshot.id,
            job_type="ml", status="SUCCEEDED", idempotency_key=new_id("idem"), parameters_json={},
            created_by=created_by, created_at=now_iso(), result_json=_result(),
        )
        session.add_all([snapshot, job])
        return job.id


def setup_function() -> None:
    init_schema()


def test_pi_review_is_role_scoped_and_immutable() -> None:
    job_id = _succeeded_job()
    client = TestClient(app)

    denied = client.post(f"/api/v1/analysis-jobs/{job_id}/review", headers=ANALYST, json={"decision": "APPROVE", "reason": "not allowed"})
    assert denied.status_code == 403

    approved = client.post(f"/api/v1/analysis-jobs/{job_id}/review", headers=PI, json={"decision": "APPROVE", "reason": "Synthetic draft is complete for engineering review."})
    assert approved.status_code == 200
    assert approved.json()["release_state"] == "LOCKED"
    assert approved.json()["decision"]["decision"] == "APPROVE"

    second = client.post(f"/api/v1/analysis-jobs/{job_id}/review", headers=PI, json={"decision": "RETURN", "reason": "A new version is required for further review."})
    assert second.status_code == 409

    review = client.get(f"/api/v1/analysis-jobs/{job_id}/review", headers=PI)
    assert review.status_code == 200
    assert review.json()["reviewable"] is False
    assert review.json()["current"]["decision"] == "APPROVE"

    research = client.get(f"/api/v1/analysis-jobs/{job_id}/research", headers=ANALYST)
    assert research.status_code == 200
    assert research.json()["review"]["decision"] == "APPROVE"
    assert research.json()["scientific_release"] is False


def test_csv_pdf_exports_keep_provenance_metrics_and_release_lock() -> None:
    job_id = _succeeded_job()
    client = TestClient(app)
    csv_response = client.get(f"/api/v1/analysis-jobs/{job_id}/exports.csv", headers=ANALYST)
    assert csv_response.status_code == 200
    assert csv_response.content.startswith(b"\xef\xbb\xbf")
    assert b"release_state" in csv_response.content
    assert b"LOCKED" in csv_response.content
    assert b"metrics.csv / Plotly figure" in csv_response.content
    assert f"research-draft-{job_id}.csv" in csv_response.headers["content-disposition"]

    pdf_response = client.get(f"/api/v1/analysis-jobs/{job_id}/exports.pdf", headers=ANALYST)
    assert pdf_response.status_code == 200
    assert pdf_response.content.startswith(b"%PDF-1.4")
    assert b"SYNTHETIC_ONLY" in pdf_response.content
    assert b"RELEASE LOCKED" in pdf_response.content
    assert f"research-draft-{job_id}.pdf" in pdf_response.headers["content-disposition"]

    cross_project = client.get(f"/api/v1/analysis-jobs/{job_id}/exports.csv", headers=OTHER_PROJECT)
    assert cross_project.status_code == 404


def test_pi_cannot_review_own_job() -> None:
    job_id = _succeeded_job(created_by="pi-1")
    client = TestClient(app)
    response = client.post(f"/api/v1/analysis-jobs/{job_id}/review", headers=PI, json={"decision": "RETURN", "reason": "The author cannot review this own draft."})
    assert response.status_code == 403


def test_returned_draft_creates_linked_revision_and_history() -> None:
    job_id = _succeeded_job()
    client = TestClient(app)
    returned = client.post(
        f"/api/v1/analysis-jobs/{job_id}/review",
        headers=PI,
        json={"decision": "RETURN", "reason": "Please add the missing validation note before review."},
    )
    assert returned.status_code == 200

    with SessionLocal() as session:
        parent = session.get(AnalysisJob, job_id)
        assert parent is not None
        snapshot_id = parent.snapshot_id

    revision = client.post(
        f"/api/v1/analysis-jobs/{job_id}/revisions",
        headers=ANALYST,
        json={
            "idempotency_key": "revision-" + uuid.uuid4().hex,
            "reason": "Added the validation note requested by the PI.",
            "snapshot_id": snapshot_id,
            "parameters": {"engine_mode": "synthetic_demo"},
        },
    )
    assert revision.status_code == 202, revision.text
    child = revision.json()["job"]
    assert child["revision_of_job_id"] == job_id
    assert child["revision_no"] == 2
    assert child["revision_note"] == "Added the validation note requested by the PI."
    assert child["status"] == "QUEUED"

    history = client.get(f"/api/v1/analysis-jobs/{job_id}/history", headers=ANALYST)
    assert history.status_code == 200
    payload = history.json()
    assert payload["root_job_id"] == job_id
    assert payload["current_job_id"] == child["id"]
    assert [item["id"] for item in payload["revisions"]] == [job_id, child["id"]]
    assert payload["revisions"][0]["reviews"][0]["decision"] == "RETURN"
    assert payload["revisions"][1]["reviews"] == []
    assert payload["release_state"] == "LOCKED"

    duplicate_revision = client.post(
        f"/api/v1/analysis-jobs/{job_id}/revisions",
        headers=ANALYST,
        json={"idempotency_key": "revision-" + uuid.uuid4().hex, "reason": "Try to create a second child version."},
    )
    assert duplicate_revision.status_code == 409

    foreign_history = client.get(f"/api/v1/analysis-jobs/{job_id}/history", headers=OTHER_PROJECT)
    assert foreign_history.status_code == 404
