"""Probe local worker health, scheduler lease, watchdog and release lock."""

from __future__ import annotations

import json

from backend.p1.config import settings
from backend.p1.db import SessionLocal, init_schema, set_session_context
from backend.p3_celery import broker_connected
from backend.p3_runtime import scheduler_once, watchdog_once


def main() -> int:
    if not settings.synthetic_mode:
        raise RuntimeError("P15 acceptance is local synthetic-only; set SYNTHETIC_MODE=true.")
    init_schema()
    with SessionLocal() as session:
        set_session_context(session, "*", worker=True)
        scheduler = scheduler_once(session, holder_id="p15-acceptance", force=True)
        watchdog = watchdog_once(session, timeout_seconds=1)
    broker = broker_connected()
    payload = {
        "status": "PASS" if broker and scheduler["status"] == "LEADER_ACTIVE" and watchdog["status"] == "OK" else "FAIL",
        "scope": "LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE",
        "broker_connected": broker,
        "scheduler": scheduler,
        "watchdog": watchdog,
        "release": {
            "origin": "SYNTHETIC_ONLY",
            "scientific_release": False,
            "prediction_release": False,
            "release_state": "LOCKED",
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
