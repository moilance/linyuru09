from __future__ import annotations

import csv
import io
import os
import uuid

import pytest
from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////tmp/p38_species_flow_{uuid.uuid4().hex}.sqlite3")

from backend.p1.app import app  # noqa: E402


client = TestClient(app)
IMPORTER = {"X-User-ID": "p38-importer", "X-Role": "system_admin", "X-Project-ID": "SYNTHETIC-PROJECT"}


@pytest.mark.parametrize("species_id", ["white-shrimp", "hard-clam", "oyster", "large-algae"])
def test_species_csv_runs_through_existing_preflight_and_submit_contract(species_id: str) -> None:
    csv_response = client.get(f"/api/v1/demo/species/{species_id}/csv", headers=IMPORTER)
    assert csv_response.status_code == 200, csv_response.text
    rows = list(csv.DictReader(io.StringIO(csv_response.text)))

    preflight = client.post(
        "/api/v1/imports/preflight",
        files={"file": (f"{species_id}-synthetic-demo.csv", csv_response.content, "text/csv")},
        data={
            "project_id": "SYNTHETIC-PROJECT",
            "farm_id": "SYN-FARM-01",
            "pond_id": "SYN-POND-01",
            "cycle_id": "SYN-CYCLE-01",
        },
        headers=IMPORTER,
    )
    assert preflight.status_code == 200, preflight.text
    import_id = preflight.json()["import"]["id"]
    assert preflight.json()["preflight"]["status"] == "READY"

    submitted = client.post(
        f"/api/v1/imports/{import_id}/submit",
        json={"acknowledge_preview": True},
        headers=IMPORTER,
    )
    assert submitted.status_code == 200, submitted.text
    payload = submitted.json()
    assert payload["import"]["status"] == "QC_PASS"
    assert payload["counts"]["accepted"] == len(rows)
    assert payload["counts"]["rejected"] == 0
    assert payload["counts"]["review"] == 0
    assert payload["source_provenance"]["original_retained_read_only"] is True
