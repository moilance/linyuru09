from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path
from io import BytesIO

import pandas as pd
from fastapi.testclient import TestClient
from openpyxl import Workbook


os.environ["DATABASE_URL"] = f"sqlite:///{Path(tempfile.gettempdir()) / f'p1_platform_test_{os.getpid()}.sqlite3'}"
os.environ["SYNTHETIC_MODE"] = "true"

from backend.p1_app import app  # noqa: E402
from backend.p1.research_adapter import build_command  # noqa: E402


client = TestClient(app)
HEADERS = {"X-User-ID": "importer-1", "X-Role": "system_admin", "X-Project-ID": "SYNTHETIC-PROJECT"}


def csv_bytes() -> bytes:
    return b"observed_at,device_id,event_id,sequence_no,salinity_g_kg,do_mg_l\n2026-12-05T09:00:00+08:00,FILE-001,FILE-E1,1,20.0,5.3\n2026-12-05T10:00:00+08:00,FILE-001,FILE-E2,2,20.2,5.1\n"


def test_manual_csv_and_plotly_contract():
    preflight = client.post("/api/v1/imports/preflight", files={"file": ("observations.csv", csv_bytes(), "text/csv")}, data={"project_id": "SYNTHETIC-PROJECT", "farm_id": "SYN-FARM-01", "pond_id": "SYN-POND-01"}, headers=HEADERS)
    assert preflight.status_code == 200, preflight.text
    import_id = preflight.json()["import"]["id"]
    submit = client.post(f"/api/v1/imports/{import_id}/submit", json={"acknowledge_preview": True}, headers=HEADERS)
    assert submit.status_code == 200, submit.text
    assert submit.json()["counts"]["accepted"] == 4
    dashboard = client.get("/api/v1/dashboard", headers=HEADERS)
    assert dashboard.status_code == 200
    assert any(item["id"] == import_id and item["filename"] == "observations.csv" for item in dashboard.json()["imports"])
    plot = client.get("/api/v1/observations/series?variable_code=salinity&farm_id=SYN-FARM-01", headers=HEADERS)
    assert plot.status_code == 200
    assert plot.json()["points"] == 2
    assert plot.json()["no_data_is_not_zero"] is True


def test_iot_persists_before_ack_and_dedupes():
    event = {"schema_version": "0.1-proposed", "device_id": "SYN-DEVICE-001", "event_id": "TEST-EVENT-1", "sequence_no": 1, "observed_at": "2026-12-05T09:00:00+08:00", "measurements": [{"channel_id": "SYN-SAL", "variable_code": "salinity", "value": 20.0, "unit": "g/kg"}], "firmware_version": "SYNTHETIC_ONLY"}
    h = {**HEADERS, "X-Device-Token": "synthetic-token"}
    first = client.post("/api/v1/iot/events", json=event, headers=h)
    second = client.post("/api/v1/iot/events", json=event, headers=h)
    assert first.status_code == 202 and first.json()["ack_after_persist"] is True
    assert second.status_code == 202 and second.json()["counts"]["duplicate"] == 1


def test_iot_sequence_overflow_is_rejected_by_contract():
    event = {"schema_version": "0.1-proposed", "device_id": "SYN-DEVICE-OVERFLOW", "event_id": "OVERFLOW-EVENT-1", "sequence_no": 2_147_483_648, "observed_at": "2026-12-05T09:00:00+08:00", "measurements": [{"channel_id": "SYN-SAL", "variable_code": "salinity", "value": 20.0, "unit": "g/kg"}], "firmware_version": "SYNTHETIC_ONLY"}
    response = client.post("/api/v1/iot/events", json=event, headers={**HEADERS, "X-Device-Token": "synthetic-token"})
    assert response.status_code == 422


def test_invalid_timezone_and_unknown_unit_are_not_qualified():
    content = b"observed_at,variable_code,value,unit\n2026-12-05 09:00:00,salinity,20,unknown\n"
    preflight = client.post("/api/v1/imports/preflight", files={"file": ("bad.csv", content, "text/csv")}, data={"project_id": "SYNTHETIC-PROJECT", "farm_id": "SYN-FARM-01", "pond_id": "SYN-POND-01"}, headers=HEADERS)
    import_id = preflight.json()["import"]["id"]
    result = client.post(f"/api/v1/imports/{import_id}/submit", json={"acknowledge_preview": True}, headers=HEADERS)
    assert result.status_code == 200
    assert result.json()["counts"]["rejected"] == 1
    assert result.json()["import"]["status"] == "QC_REJECT"


def test_uploader_cannot_self_freeze_and_jobs_are_queued():
    preflight = client.post("/api/v1/imports/preflight", files={"file": ("freeze.csv", csv_bytes(), "text/csv")}, data={"project_id": "SYNTHETIC-PROJECT", "farm_id": "SYN-FARM-01", "pond_id": "SYN-POND-01"}, headers={**HEADERS, "X-User-ID": "uploader"})
    import_id = preflight.json()["import"]["id"]
    client.post(f"/api/v1/imports/{import_id}/submit", json={"acknowledge_preview": True}, headers={**HEADERS, "X-User-ID": "uploader"})
    blocked = client.post("/api/v1/snapshots/freeze", json={"import_ids": [import_id], "name": "test", "approval_note": "This is a synthetic review note."}, headers={**HEADERS, "X-User-ID": "uploader", "X-Role": "pi"})
    assert blocked.status_code == 403


def test_xlsx_uses_same_normalized_contract_and_formulas_are_rejected():
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["observed_at", "variable_code", "value", "unit"])
    sheet.append(["2026-12-05T11:00:00+08:00", "salinity", "21.0", "ppt"])
    payload = BytesIO()
    workbook.save(payload)
    preflight = client.post("/api/v1/imports/preflight", files={"file": ("observations.xlsx", payload.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}, data={"project_id": "SYNTHETIC-PROJECT", "farm_id": "SYN-FARM-01", "pond_id": "SYN-POND-01"}, headers=HEADERS)
    assert preflight.status_code == 200, preflight.text
    import_id = preflight.json()["import"]["id"]
    submitted = client.post(f"/api/v1/imports/{import_id}/submit", json={"acknowledge_preview": True}, headers=HEADERS)
    assert submitted.json()["counts"]["accepted"] == 1

    formula = Workbook()
    formula.active.append(["observed_at", "salinity"])
    formula.active.append(["2026-12-05T12:00:00+08:00", "=1+1"])
    formula_payload = BytesIO()
    formula.save(formula_payload)
    rejected = client.post("/api/v1/imports/preflight", files={"file": ("formula.xlsx", formula_payload.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}, data={"project_id": "SYNTHETIC-PROJECT", "farm_id": "SYN-FARM-01", "pond_id": "SYN-POND-01"}, headers=HEADERS)
    assert rejected.status_code == 422
    assert "公式" in rejected.json()["detail"]


def test_conflicting_iot_replay_isolated_and_freeze_creates_queued_job():
    event = {"schema_version": "0.1-proposed", "device_id": "SYN-DEVICE-001", "event_id": "CONFLICT-EVENT-1", "sequence_no": 9, "observed_at": "2026-12-05T13:00:00+08:00", "measurements": [{"channel_id": "SYN-SAL", "variable_code": "salinity", "value": 20.0, "unit": "g/kg"}], "firmware_version": "SYNTHETIC_ONLY"}
    h = {**HEADERS, "X-Device-Token": "synthetic-token"}
    assert client.post("/api/v1/iot/events", json=event, headers=h).status_code == 202
    event["measurements"][0]["value"] = 99.0
    conflict = client.post("/api/v1/iot/events", json=event, headers=h)
    assert conflict.status_code == 202
    assert conflict.json()["counts"]["conflict"] == 1

    csv = b"observed_at,device_id,event_id,sequence_no,salinity_g_kg\n2026-12-05T14:00:00+08:00,FILE-FREEZE,FREEZE-E1,1,19.8\n"
    uploader = {**HEADERS, "X-User-ID": "batch-uploader", "X-Role": "importer"}
    preflight = client.post("/api/v1/imports/preflight", files={"file": ("freeze-unique.csv", csv, "text/csv")}, data={"project_id": "SYNTHETIC-PROJECT", "farm_id": "SYN-FARM-01", "pond_id": "SYN-POND-01"}, headers=uploader)
    import_id = preflight.json()["import"]["id"]
    assert client.post(f"/api/v1/imports/{import_id}/submit", json={"acknowledge_preview": True}, headers=uploader).json()["import"]["status"] == "QC_PASS"
    pi = {**HEADERS, "X-User-ID": "independent-pi", "X-Role": "pi"}
    frozen = client.post("/api/v1/snapshots/freeze", json={"import_ids": [import_id], "name": "P1 synthetic freeze", "approval_note": "Independent PI review of synthetic intake."}, headers=pi)
    assert frozen.status_code == 200, frozen.text
    snapshot_id = frozen.json()["snapshot"]["id"]
    snapshots = client.get("/api/v1/snapshots", headers=pi)
    assert snapshots.status_code == 200
    assert any(item["id"] == snapshot_id and item["manifest_json"]["counts"]["observations"] == 1 for item in snapshots.json())
    job = client.post("/api/v1/analysis-jobs", json={"snapshot_id": snapshot_id, "job_type": "biostatistics", "idempotency_key": "p1-job-freeze-1", "parameters": {"engine_mode": "fixture"}}, headers={**HEADERS, "X-Role": "analyst"})
    assert job.status_code == 202
    assert job.json()["job"]["status"] == "QUEUED"
    assert job.json()["worker"] == "CELERY_NOT_CONNECTED"


def test_research_adapter_is_allowlisted_without_shell_strings():
    command = build_command("fixture", output_dir="/private/tmp/p1-fixture")
    assert command[1:3] == ["integrated.py", "demo"]
    assert "--shell" not in command
    try:
        build_command("python -c", output_dir="/private/tmp/p1-fixture")
    except ValueError:
        pass
    else:
        raise AssertionError("arbitrary research engine mode must be rejected")

