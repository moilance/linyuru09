from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{Path('/private/tmp') / 'p4_role_negative.sqlite3'}")

from backend.p1.config import settings  # noqa: E402
from backend.p1_app import app  # noqa: E402


client = TestClient(app)
CSV = b"observed_at,device_id,event_id,sequence_no,salinity_g_kg\n2026-12-05T09:00:00+08:00,NEG-DEVICE,NEG-E1,1,20.0\n"


def _headers(user_id: str, role: str, project_id: str) -> dict[str, str]:
    return {"X-User-ID": user_id, "X-Role": role, "X-Project-ID": project_id}


def test_viewer_cannot_preflight_import_and_analyst_cannot_submit_iot():
    previous_auth_mode = settings.auth_mode
    try:
        object.__setattr__(settings, "auth_mode", "synthetic_headers")
        viewer = client.post(
            "/api/v1/imports/preflight",
            files={"file": ("negative.csv", CSV, "text/csv")},
            data={"project_id": "SYNTHETIC-PROJECT"},
            headers=_headers("negative-viewer", "viewer", "SYNTHETIC-PROJECT"),
        )
        assert viewer.status_code == 403

        analyst = client.post(
            "/api/v1/iot/events",
            json={
                "schema_version": "0.1-proposed",
                "device_id": "SYN-DEVICE-001",
                "event_id": "NEG-IOT-ANALYST",
                "sequence_no": 1,
                "observed_at": "2026-12-05T09:00:00+08:00",
                "measurements": [{"channel_id": "SYN-SAL", "variable_code": "salinity", "value": 20, "unit": "g/kg"}],
                "firmware_version": "SYNTHETIC_ONLY",
            },
            headers={**_headers("negative-analyst", "analyst", "SYNTHETIC-PROJECT"), "X-Device-Token": "synthetic-token"},
        )
        assert analyst.status_code == 403
    finally:
        object.__setattr__(settings, "auth_mode", previous_auth_mode)


def test_other_project_cannot_read_import_detail():
    previous_auth_mode = settings.auth_mode
    try:
        object.__setattr__(settings, "auth_mode", "synthetic_headers")
        owner = _headers("negative-importer", "importer", "SYNTHETIC-PROJECT")
        created = client.post(
            "/api/v1/imports/preflight",
            files={"file": ("scope-negative.csv", CSV, "text/csv")},
            data={"project_id": "SYNTHETIC-PROJECT"},
            headers=owner,
        )
        assert created.status_code == 200, created.text
        import_id = created.json()["import"]["id"]

        cross_project = client.get(
            f"/api/v1/imports/{import_id}",
            headers=_headers("other-project-viewer", "viewer", "OTHER-PROJECT"),
        )
        assert cross_project.status_code == 404
    finally:
        object.__setattr__(settings, "auth_mode", previous_auth_mode)
