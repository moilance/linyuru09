from __future__ import annotations

import csv
import io
import os
import uuid

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////tmp/p37_species_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402


client = TestClient(app)
VIEWER = {"X-User-ID": "p37-viewer", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"}


def test_catalog_exposes_four_species_with_api_backed_figures_and_lock() -> None:
    response = client.get("/api/v1/demo/species", headers=VIEWER)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["origin"] == "SYNTHETIC_ONLY"
    assert payload["release_state"] == "LOCKED"
    assert {item["common_name"] for item in payload["species"]} == {"白蝦", "文蛤", "牡蠣", "大型藻類"}
    for item in payload["species"]:
        assert item["dataset"]["observations"] > item["dataset"]["qc_pass"]
        assert item["rows"] == item["dataset"]["observations"]
        assert sum(len(trace["x"]) for trace in item["figure"]["data"]) == item["dataset"]["observations"]
        assert item["figure"]["data"]
        assert item["origin"] == "SYNTHETIC_ONLY"

        csv_response = client.get(f"/api/v1/demo/species/{item['id']}/csv", headers=VIEWER)
        rows = list(csv.DictReader(io.StringIO(csv_response.text)))
        assert len(rows) == item["dataset"]["observations"]
        assert sum(row["qc_status"] == "PASS" for row in rows) == item["dataset"]["qc_pass"]


def test_species_csv_is_downloadable_and_has_common_contract_fields() -> None:
    response = client.get("/api/v1/demo/species/white-shrimp/csv", headers=VIEWER)
    assert response.status_code == 200, response.text
    assert "attachment" in response.headers["content-disposition"]
    assert response.text.splitlines()[0] == "dataset_id,species,observed_at,variable_code,value,unit,qc_status,source_type"
    assert "white-shrimp,白蝦," in response.text


def test_species_csv_rejects_unknown_dataset() -> None:
    response = client.get("/api/v1/demo/species/unknown/csv", headers=VIEWER)
    assert response.status_code == 404
