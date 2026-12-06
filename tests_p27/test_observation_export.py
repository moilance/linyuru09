from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p27_observation_export_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import Observation, SessionLocal, init_schema, new_id, now_iso  # noqa: E402


client = TestClient(app)
VIEWER = {"X-User-ID": "p27-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p27-other", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


def add_row(*, project_id: str = "SYNTHETIC-PROJECT", status: str = "PASS", variable: str = "salinity") -> str:
    row_id = new_id("obs")
    timestamp = now_iso()
    with SessionLocal.begin() as session:
        session.add(Observation(
            id=row_id, project_id=project_id, farm_id="SYN-FARM-01", pond_id="SYN-POND-01", cycle_id="SYN-CYCLE-01", study_id=None,
            source_id=f"fixture:{row_id}", source_type="manual_file", artifact_id=None, import_id=None, device_id="SYN-DEVICE-001",
            event_id=row_id, sequence_no=1, channel_id=f"channel-{variable}", variable_code=variable, value=20.0, unit="g/kg",
            observed_at_utc=timestamp, observed_at_raw=timestamp, offset_minutes=0, received_at=timestamp, available_at=timestamp,
            qc_at=timestamp if status == "PASS" else None, qc_status=status, qc_reasons=[], source_row_no=None,
            calibration_version="SYNTHETIC_ONLY", mapping_version="p27-v1", raw_payload={"private": "fixture"},
            content_hash=uuid.uuid4().hex + "0" * 32, dedupe_key=uuid.uuid4().hex + "0" * 32,
        ))
    return row_id


def test_csv_export_is_qc_filtered_and_redacted() -> None:
    init_schema()
    pass_id = add_row(status="PASS")
    review_id = add_row(status="REVIEW")
    response = client.get("/api/v1/observations/export.csv?farm_id=SYN-FARM-01&qc_status=PASS", headers=VIEWER)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert "observations-SYNTHETIC-PROJECT-pass.csv" in response.headers["content-disposition"]
    assert pass_id in response.text
    assert review_id not in response.text
    assert "raw_payload" not in response.text
    assert "private" not in response.text
    assert "qc_status" in response.text


def test_csv_export_is_project_scoped_and_validates_status() -> None:
    init_schema()
    foreign_id = add_row(project_id="OTHER-PROJECT")
    response = client.get("/api/v1/observations/export.csv?farm_id=SYN-FARM-01&qc_status=PASS", headers=VIEWER)
    assert response.status_code == 200, response.text
    assert foreign_id not in response.text
    other = client.get("/api/v1/observations/export.csv?farm_id=SYN-FARM-01&qc_status=PASS", headers=OTHER_PROJECT)
    assert other.status_code == 200
    assert foreign_id in other.text
    invalid = client.get("/api/v1/observations/export.csv?qc_status=UNKNOWN", headers=VIEWER)
    assert invalid.status_code == 422
