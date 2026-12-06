"""Exercise the P16 audit API with a synthetic manual intake."""

from __future__ import annotations

import json
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.p1.app import app
from backend.p1.config import settings
from backend.p1.db import engine, init_schema


def main() -> int:
    if not settings.synthetic_mode:
        raise RuntimeError("P16 acceptance is synthetic-only; set SYNTHETIC_MODE=true.")
    init_schema()
    project = "SYNTHETIC-PROJECT"
    importer = {"X-User-ID": "p16-runtime-importer", "X-Role": "importer", "X-Project-ID": project}
    admin = {"X-User-ID": "p16-runtime-admin", "X-Role": "system_admin", "X-Project-ID": project}
    viewer = {"X-User-ID": "p16-runtime-viewer", "X-Role": "viewer", "X-Project-ID": project}
    csv = b"observed_at,device_id,event_id,sequence_no,salinity_g_kg\n2026-12-06T09:00:00+08:00,UNKNOWN,P16-RUNTIME,1,20.0\n"
    filename = f"p16-runtime-{uuid.uuid4().hex}.csv"
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/imports/preflight",
            files={"file": (filename, csv, "text/csv")},
            data={"project_id": project},
            headers=importer,
        )
        if created.status_code != 200:
            raise RuntimeError(f"preflight failed: {created.status_code} {created.text}")
        import_id = created.json()["import"]["id"]
        audit = client.get("/api/v1/audit-events?resource_type=import_batch&limit=100", headers=admin)
        forbidden = client.get("/api/v1/audit-events", headers=viewer)
        foreign = client.get("/api/v1/audit-events", headers={**admin, "X-Project-ID": "OTHER-PROJECT"})
    events = audit.json().get("events", [])
    matched = next((event for event in events if event["resource_id"] == import_id), None)
    with engine.connect() as connection:
        revision = connection.execute(text("select version_num from alembic_version")).scalar_one_or_none()
        rls = None
        if settings.database_url.startswith("postgres"):
            rls = connection.execute(text("select relrowsecurity, relforcerowsecurity from pg_class where oid='public.audit_events'::regclass")).one()
    payload = {
        "status": "PASS" if matched and forbidden.status_code == 403 and foreign.status_code == 200 and not foreign.json()["events"] else "FAIL",
        "scope": "LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE",
        "database": settings.database_url.split(":", 1)[0],
        "migration": revision,
        "audit_event": {"action": matched["action"] if matched else None, "event_hash_length": len(matched["event_hash"]) if matched else 0},
        "authorization": {"system_admin": audit.status_code, "viewer": forbidden.status_code, "cross_project_event_count": len(foreign.json().get("events", []))},
        "rls": {"rowsecurity": bool(rls[0]), "forcerowsecurity": bool(rls[1])} if rls else "SQLITE_NOT_APPLICABLE",
        "release": {"origin": "SYNTHETIC_ONLY", "scientific_release": False, "prediction_release": False, "release_state": "LOCKED"},
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
