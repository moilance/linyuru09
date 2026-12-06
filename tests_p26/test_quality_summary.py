from __future__ import annotations

import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p26_quality_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import Observation, SessionLocal, init_schema, new_id, now_iso  # noqa: E402


client = TestClient(app)
VIEWER = {"X-User-ID": "p26-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER_PROJECT = {"X-User-ID": "p26-other", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


def add_observation(*, project_id: str = "SYNTHETIC-PROJECT", variable: str = "salinity", status: str = "PASS", value: float | None = 20.0) -> str:
    observation_id = new_id("obs")
    timestamp = now_iso()
    with SessionLocal.begin() as session:
        session.add(Observation(
            id=observation_id, project_id=project_id, farm_id="SYN-FARM-01", pond_id="SYN-POND-01", cycle_id="SYN-CYCLE-01", study_id=None,
            source_id=f"fixture:{observation_id}", source_type="manual_file", artifact_id=None, import_id=None,
            device_id="SYN-DEVICE-001", event_id=observation_id, sequence_no=1, channel_id=f"channel-{variable}", variable_code=variable,
            value=value, unit="g/kg" if variable == "salinity" else "mg/L", observed_at_utc=timestamp, observed_at_raw=timestamp,
            offset_minutes=0, received_at=timestamp, available_at=timestamp, qc_at=timestamp if status != "REVIEW" else None,
            qc_status=status, qc_reasons=["MISSING_VALUE"] if value is None else [], source_row_no=None, calibration_version="SYNTHETIC_ONLY",
            mapping_version="p26-v1", raw_payload={}, content_hash=uuid.uuid4().hex + "0" * 32, dedupe_key=uuid.uuid4().hex + "0" * 32,
        ))
    return observation_id


def test_quality_summary_returns_api_derived_distribution_and_plotly() -> None:
    init_schema()
    before = client.get("/api/v1/observations/quality-summary?farm_id=SYN-FARM-01", headers=VIEWER)
    assert before.status_code == 200, before.text
    baseline = before.json()
    add_observation(variable="salinity", status="PASS", value=20.0)
    add_observation(variable="salinity", status="REVIEW", value=None)
    add_observation(variable="do", status="REJECT", value=1.2)
    response = client.get("/api/v1/observations/quality-summary?farm_id=SYN-FARM-01", headers=VIEWER)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["observations_total"] == baseline["observations_total"] + 3
    assert payload["missing_values"] == baseline["missing_values"] + 1
    assert payload["qc_status_counts"]["PASS"] == baseline["qc_status_counts"]["PASS"] + 1
    assert payload["qc_status_counts"]["REVIEW"] == baseline["qc_status_counts"]["REVIEW"] + 1
    assert payload["qc_status_counts"]["REJECT"] == baseline["qc_status_counts"]["REJECT"] + 1
    assert {row["variable_code"] for row in payload["variables"]} == {"salinity", "do"}
    assert len(payload["figure"]["data"]) == 3
    assert payload["source"] == "PostgreSQL observation query"
    assert payload["release_state"] == "LOCKED"
    assert payload["scientific_release"] is False
    assert payload["prediction_release"] is False


def test_quality_summary_is_project_scoped() -> None:
    init_schema()
    before = client.get("/api/v1/observations/quality-summary?farm_id=SYN-FARM-01", headers=VIEWER)
    before_other = client.get("/api/v1/observations/quality-summary?farm_id=SYN-FARM-01", headers=OTHER_PROJECT)
    assert before.status_code == 200, before.text
    assert before_other.status_code == 200, before_other.text
    add_observation(project_id="OTHER-PROJECT", variable="salinity", status="PASS")
    response = client.get("/api/v1/observations/quality-summary?farm_id=SYN-FARM-01", headers=VIEWER)
    assert response.status_code == 200, response.text
    assert response.json()["observations_total"] == before.json()["observations_total"]
    other = client.get("/api/v1/observations/quality-summary?farm_id=SYN-FARM-01", headers=OTHER_PROJECT)
    assert other.status_code == 200
    assert other.json()["observations_total"] == before_other.json()["observations_total"] + 1
