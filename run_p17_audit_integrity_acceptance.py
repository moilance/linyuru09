"""Verify P17 audit hashes and PostgreSQL append-only enforcement locally."""

from __future__ import annotations

import json
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.p1.app import app
from backend.p1.config import settings
from backend.p1.db import AuditEvent, SessionLocal, engine, init_schema


def main() -> int:
    if not settings.synthetic_mode:
        raise RuntimeError("P17 acceptance is synthetic-only; set SYNTHETIC_MODE=true.")
    init_schema()
    project = "SYNTHETIC-PROJECT"
    admin = {"X-User-ID": "p17-runtime-admin", "X-Role": "system_admin", "X-Project-ID": project}
    importer = {"X-User-ID": "p17-runtime-importer", "X-Role": "importer", "X-Project-ID": project}
    csv = b"observed_at,device_id,event_id,sequence_no,salinity_g_kg\n2026-12-06T09:00:00+08:00,UNKNOWN,P17-RUNTIME,1,20.0\n"
    event_id = None
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/imports/preflight",
            files={"file": (f"p17-{uuid.uuid4().hex}.csv", csv, "text/csv")},
            data={"project_id": project}, headers=importer,
        )
        if created.status_code != 200:
            raise RuntimeError(f"preflight failed: {created.status_code} {created.text}")
        import_id = created.json()["import"]["id"]
        listed = client.get("/api/v1/audit-events?resource_type=import_batch&limit=100", headers=admin)
        integrity = client.get("/api/v1/audit-events/integrity", headers=admin)
        event = next(item for item in listed.json()["events"] if item["resource_id"] == import_id)
        event_id = event["id"]

    trigger_status = "SQLITE_NOT_APPLICABLE"
    if settings.database_url.startswith("postgres"):
        try:
            with engine.begin() as connection:
                connection.execute(text("UPDATE audit_events SET reason = 'tamper probe' WHERE id = :event_id"), {"event_id": event_id})
        except Exception as exc:
            trigger_status = "PASS" if "append-only" in str(exc) else "FAIL"
        else:
            trigger_status = "FAIL"

    payload = {
        "status": "PASS" if integrity.json()["status"] == "PASS" and trigger_status in {"PASS", "SQLITE_NOT_APPLICABLE"} else "FAIL",
        "scope": "LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE",
        "database": settings.database_url.split(":", 1)[0],
        "integrity": {"status": integrity.json()["status"], "checked_events": integrity.json()["checked_events"], "invalid_event_ids": integrity.json()["invalid_event_ids"]},
        "append_only_trigger": trigger_status,
        "release": {"origin": "SYNTHETIC_ONLY", "scientific_release": False, "prediction_release": False, "release_state": "LOCKED"},
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
