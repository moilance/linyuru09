import os
from pathlib import Path


os.environ["AQUA_DB_PATH"] = str(Path(__file__).parent / "test_platform.sqlite3")

from fastapi.testclient import TestClient

from backend.main import app


client = TestClient(app)


def test_health_and_dashboard():
    assert client.get("/api/health").status_code == 200
    payload = client.get("/api/dashboard").json()
    assert payload["snapshot"]["report"]["origin"] == "SYNTHETIC_ONLY"
    assert payload["backend"]["mode"] == "local_sqlite"


def test_csv_upload_stats_and_prediction():
    csv_content = b"pond_id,temp,do,y\nP1,25.1,6.2,0\nP2,26.2,5.1,1\nP3,24.8,7.0,0\nP4,27.0,4.6,1\nP5,25.8,5.3,1\nP6,24.9,6.8,0\nP7,26.7,4.8,1\nP8,25.2,6.4,0\nP9,27.1,4.5,1\nP10,24.7,7.1,0\nP11,26.4,5.0,1\nP12,25.0,6.7,0\n"
    response = client.post(
        "/api/upload_data",
        files={"file": ("demo.csv", csv_content, "text/csv")},
        headers={"X-Tenant-ID": "test-farm"},
    )
    assert response.status_code == 200, response.text
    dataset_id = response.json()["dataset"]["id"]
    analysis = client.post(
        "/api/analyze",
        json={"dataset_id": dataset_id, "target_column": "y", "feature_columns": ["temp", "do"]},
        headers={"X-Tenant-ID": "test-farm"},
    )
    assert analysis.status_code == 200, analysis.text
    assert analysis.json()["result"]["prediction"]["status"] == "READY"


def test_iot_ingest_is_tenant_scoped():
    response = client.post(
        "/api/iot/observations",
        json={
            "device_id": "DO-001",
            "farm_id": "F01",
            "pond_id": "P01",
            "observed_at": "2026-12-05T09:00:00+08:00",
            "values": {"temperature_c": 25.4, "dissolved_oxygen_mg_l": 6.7},
        },
        headers={"X-Tenant-ID": "test-farm"},
    )
    assert response.status_code == 200
    rows = client.get("/api/iot/observations", headers={"X-Tenant-ID": "test-farm"}).json()
    assert rows[0]["device_id"] == "DO-001"
