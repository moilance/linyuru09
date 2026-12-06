from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p28_export_audit_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import Observation, SessionLocal, init_schema, new_id, now_iso  # noqa: E402


client = TestClient(app)
VIEWER = {"X-User-ID": "p28-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}
ADMIN = {"X-User-ID": "p28-admin", "X-Role": "system_admin", "X-Project-ID": "SYNTHETIC-PROJECT"}


def add_row() -> None:
    row_id = new_id("obs")
    timestamp = now_iso()
    with SessionLocal.begin() as session:
        session.add(Observation(
            id=row_id, project_id="SYNTHETIC-PROJECT", farm_id="SYN-FARM-01", pond_id="SYN-POND-01", cycle_id="SYN-CYCLE-01", study_id=None,
            source_id=f"fixture:{row_id}", source_type="manual_file", artifact_id=None, import_id=None, device_id="SYN-DEVICE-001",
            event_id=row_id, sequence_no=1, channel_id="channel-salinity", variable_code="salinity", value=20.0, unit="g/kg",
            observed_at_utc=timestamp, observed_at_raw=timestamp, offset_minutes=0, received_at=timestamp, available_at=timestamp,
            qc_at=timestamp, qc_status="PASS", qc_reasons=[], source_row_no=None, calibration_version="SYNTHETIC_ONLY",
            mapping_version="p28-v1", raw_payload={"private": "fixture"}, content_hash=uuid.uuid4().hex + "0" * 32, dedupe_key=uuid.uuid4().hex + "0" * 32,
        ))


def test_export_returns_id_and_writes_redacted_audit_event() -> None:
    init_schema()
    add_row()
    response = client.get("/api/v1/observations/export.csv?farm_id=SYN-FARM-01&qc_status=PASS", headers=VIEWER)
    assert response.status_code == 200, response.text
    export_id = response.headers.get("x-export-id")
    assert export_id and export_id.startswith("export_")
    audit = client.get("/api/v1/audit-events?action=OBSERVATION_EXPORT_REQUESTED", headers=ADMIN)
    assert audit.status_code == 200, audit.text
    event = next(item for item in audit.json()["events"] if item["resource_id"] == export_id)
    assert event["actor_id"] == "p28-viewer"
    assert event["metadata_json"]["schema_version"] == "p27-observation-export-v1"
    assert event["metadata_json"]["qc_status"] == "PASS"
