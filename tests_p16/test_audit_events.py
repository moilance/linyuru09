from __future__ import annotations

import os
import uuid
from pathlib import Path

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p16_audit_{uuid.uuid4().hex}.db")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import init_schema  # noqa: E402


client = TestClient(app)
IMPORTER = {"X-User-ID": "p16-importer", "X-Role": "importer", "X-Project-ID": "SYNTHETIC-PROJECT"}
ADMIN = {"X-User-ID": "p16-admin", "X-Role": "system_admin", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_ADMIN = {"X-User-ID": "p16-other-admin", "X-Role": "system_admin", "X-Project-ID": "OTHER-PROJECT"}
CSV = b"observed_at,device_id,event_id,sequence_no,salinity_g_kg\n2026-12-06T09:00:00+08:00,UNKNOWN,E-AUDIT,1,20.0\n"


def test_sensitive_actions_are_recorded_and_admin_can_read_project_scope() -> None:
    init_schema()
    response = client.post(
        "/api/v1/imports/preflight",
        files={"file": ("p16-audit.csv", CSV, "text/csv")},
        data={"project_id": "SYNTHETIC-PROJECT"},
        headers=IMPORTER,
    )
    assert response.status_code == 200, response.text
    import_id = response.json()["import"]["id"]

    audit = client.get("/api/v1/audit-events?resource_type=import_batch", headers=ADMIN)
    assert audit.status_code == 200, audit.text
    events = audit.json()["events"]
    event = next(item for item in events if item["resource_id"] == import_id)
    assert event["action"] == "IMPORT_PREFLIGHTED"
    assert event["actor_id"] == "p16-importer"
    assert event["metadata_json"]["sha256"]
    assert len(event["event_hash"]) == 64
    assert "raw_payload" not in event["metadata_json"]

    foreign = client.get("/api/v1/audit-events", headers=OTHER_ADMIN)
    assert foreign.status_code == 200
    assert foreign.json()["events"] == []


def test_audit_read_is_admin_only_and_no_mutation_route_exists() -> None:
    viewer = client.get("/api/v1/audit-events", headers={"X-User-ID": "p16-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"})
    assert viewer.status_code == 403
    assert client.post("/api/v1/audit-events", headers=ADMIN, json={}).status_code == 405
