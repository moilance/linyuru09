from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ["SYNTHETIC_MODE"] = "true"
os.environ["AUTH_MODE"] = "synthetic_headers"
os.environ["DATABASE_URL"] = f"sqlite:////private/tmp/p7_role_isolation_{uuid.uuid4().hex}.db"

from backend.p1.app import app  # noqa: E402
from backend.p1.db import AnalysisJob, SessionLocal, Snapshot, init_schema, new_id, now_iso  # noqa: E402


ROLES = ("viewer", "importer", "analyst", "pi", "qc_reviewer", "system_admin")
CSV = b"observed_at,temperature\n2026-12-06T00:00:00Z,28.0\n"


def _headers(user_id: str, role: str, project_id: str) -> dict[str, str]:
    return {"X-User-ID": user_id, "X-Role": role, "X-Project-ID": project_id}


def _job() -> str:
    with SessionLocal.begin() as session:
        snapshot = Snapshot(
            id=new_id("snapshot"), project_id="SYNTHETIC-PROJECT", name="P7 role fixture",
            created_by="p7-test", created_at=now_iso(), status="FROZEN",
            manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="d" * 64,
        )
        job = AnalysisJob(
            id=new_id("job"), project_id="SYNTHETIC-PROJECT", snapshot_id=snapshot.id,
            job_type="ml", status="SUCCEEDED", idempotency_key=new_id("idem"),
            parameters_json={}, created_by="p7-test", created_at=now_iso(),
            result_json={
                "origin": "SYNTHETIC_ONLY", "scientific_release": False,
                "prediction_release": False, "artifact_root": "storage/p7-role-fixture",
                "engine_entrypoint": "integrated.py demo",
                "verification": {"database_integrity": True, "checked_output_files": 1},
            },
        )
        session.add_all([snapshot, job])
        return job.id


def setup_module() -> None:
    init_schema()


def test_all_allowed_roles_can_only_read_locked_gate() -> None:
    job_id = _job()
    client = TestClient(app)

    for role in ROLES:
        response = client.get(
            f"/api/v1/analysis-jobs/{job_id}/release-gate",
            headers=_headers(f"p7-{role}", role, "SYNTHETIC-PROJECT"),
        )
        assert response.status_code == 200, (role, response.text)
        payload = response.json()
        assert payload["status"] == "BLOCKED"
        assert payload["release_state"] == "LOCKED"
        assert payload["can_publish"] is False


def test_scope_role_and_publish_negative_paths() -> None:
    job_id = _job()
    client = TestClient(app)

    cross_project = client.get(
        f"/api/v1/analysis-jobs/{job_id}/release-gate",
        headers=_headers("p7-cross", "viewer", "OTHER-PROJECT"),
    )
    assert cross_project.status_code == 404

    invalid_role = client.get(
        f"/api/v1/analysis-jobs/{job_id}/release-gate",
        headers=_headers("p7-invalid", "operator", "SYNTHETIC-PROJECT"),
    )
    assert invalid_role.status_code == 403

    publish_path = client.post(
        f"/api/v1/analysis-jobs/{job_id}/publish",
        headers=_headers("p7-viewer", "viewer", "SYNTHETIC-PROJECT"),
    )
    assert publish_path.status_code == 404


def test_write_capabilities_are_denied_at_api_boundary() -> None:
    client = TestClient(app)
    viewer_import = client.post(
        "/api/v1/imports/preflight",
        files={"file": ("p7-negative.csv", CSV, "text/csv")},
        data={"project_id": "SYNTHETIC-PROJECT"},
        headers=_headers("p7-viewer", "viewer", "SYNTHETIC-PROJECT"),
    )
    assert viewer_import.status_code == 403

    analyst_iot = client.post(
        "/api/v1/iot/events",
        json={
            "schema_version": "0.1-proposed", "device_id": "SYN-DEVICE-001",
            "event_id": "P7-NEGATIVE-IOT", "sequence_no": 1,
            "observed_at": "2026-12-06T00:00:00Z",
            "measurements": [{"channel_id": "SYN-SAL", "variable_code": "salinity", "value": 20, "unit": "g/kg"}],
            "firmware_version": "SYNTHETIC_ONLY",
        },
        headers={**_headers("p7-analyst", "analyst", "SYNTHETIC-PROJECT"), "X-Device-Token": "synthetic-token"},
    )
    assert analyst_iot.status_code == 403
