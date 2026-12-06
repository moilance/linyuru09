from __future__ import annotations

import os
import uuid
from pathlib import Path

from fastapi.testclient import TestClient


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:////private/tmp/p17_audit_{uuid.uuid4().hex}.db")

from backend.p1.app import app  # noqa: E402
from backend.p1.db import AuditEvent, SessionLocal, init_schema, record_audit_event  # noqa: E402


client = TestClient(app)
ADMIN = {"X-User-ID": "p17-admin", "X-Role": "system_admin", "X-Project-ID": "SYNTHETIC-PROJECT"}


def test_integrity_endpoint_recomputes_event_hash_and_fails_closed_on_tamper() -> None:
    init_schema()
    with SessionLocal.begin() as session:
        event = record_audit_event(
            session, project_id="SYNTHETIC-PROJECT", actor_id="p17-test", actor_role="system_admin",
            action="P17_TEST", resource_type="fixture", resource_id="p17-fixture", metadata={"safe": True},
        )
        event_id = event.id

    valid = client.get("/api/v1/audit-events/integrity", headers=ADMIN)
    assert valid.status_code == 200, valid.text
    assert valid.json()["status"] == "PASS"

    with SessionLocal.begin() as session:
        tampered = session.get(AuditEvent, event_id)
        assert tampered is not None
        tampered.reason = "tampered without re-hash"

    blocked = client.get("/api/v1/audit-events/integrity", headers=ADMIN)
    assert blocked.status_code == 200, blocked.text
    assert blocked.json()["status"] == "BLOCKED"
    assert event_id in blocked.json()["invalid_event_ids"]
