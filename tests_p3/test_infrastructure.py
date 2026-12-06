from __future__ import annotations

import os
import secrets
import uuid
from pathlib import Path

import pytest
from fastapi import HTTPException


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{Path('/private/tmp') / ('p3_infra_' + uuid.uuid4().hex + '.sqlite3')}")
os.environ.setdefault("JWT_HS256_SECRET", secrets.token_urlsafe(32))

from backend.p1.auth import decode_access_token, get_principal, mint_access_token  # noqa: E402
from backend.p1.config import settings  # noqa: E402
from backend.p1.db import AnalysisJob, SessionLocal, Snapshot, init_schema, new_id, now_iso  # noqa: E402
from backend.p3_dispatch import dispatch_pending_once, enqueue_job  # noqa: E402
from backend.p3_runtime import acquire_lease, scheduler_once, watchdog_once  # noqa: E402
import backend.p3_dispatch as dispatch_module  # noqa: E402
import backend.p3_celery as celery_module  # noqa: E402

# The full test suite imports the shared settings singleton before this module;
# inject the ephemeral test secret without adding a source-controlled fallback.
if not settings.jwt_hs256_secret:
    object.__setattr__(settings, "jwt_hs256_secret", os.environ["JWT_HS256_SECRET"])


@pytest.fixture(scope="module", autouse=True)
def schema() -> None:
    init_schema()


def make_job(status: str = "QUEUED", heartbeat_at: str | None = None) -> AnalysisJob:
    snapshot_id = new_id("snap")
    job_id = new_id("job")
    job = AnalysisJob(
        id=job_id, project_id="SYNTHETIC-PROJECT", snapshot_id=snapshot_id, job_type="biostatistics",
        status=status, idempotency_key="p3-" + uuid.uuid4().hex, parameters_json={"engine_mode": "demo"},
        created_by="p3-test", created_at=now_iso(), heartbeat_at=heartbeat_at,
    )
    with SessionLocal.begin() as session:
        session.add(Snapshot(id=snapshot_id, project_id="SYNTHETIC-PROJECT", name="P3 test snapshot", created_by="p3-test", created_at=now_iso(), manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="2" * 64))
        session.add(job)
    return job


def test_hs256_token_requires_signature_and_carries_project_scope():
    original_mode = settings.auth_mode
    object.__setattr__(settings, "auth_mode", "jwt_hs256")
    try:
        token = mint_access_token(user_id="jwt-user", role="analyst", project_id="PROJECT-42", farm_id="FARM-7")
        claims = decode_access_token("Bearer " + token)
        principal = get_principal(authorization="Bearer " + token)
        assert claims["sub"] == "jwt-user"
        assert principal.project_id == "PROJECT-42"
        assert principal.farm_id == "FARM-7"
        parts = token.split(".")
        altered_signature = ("A" if parts[2][0] != "A" else "B") + parts[2][1:]
        with pytest.raises(HTTPException) as invalid:
            decode_access_token("Bearer " + ".".join([parts[0], parts[1], altered_signature]))
        assert invalid.value.status_code == 401
    finally:
        object.__setattr__(settings, "auth_mode", original_mode)


def test_outbox_is_durable_when_celery_is_unavailable(monkeypatch: pytest.MonkeyPatch):
    job = make_job()
    with SessionLocal.begin() as session:
        enqueue_job(session, session.get(AnalysisJob, job.id))
    monkeypatch.setattr(dispatch_module, "celery_available", lambda: False)
    with SessionLocal() as session:
        summary = dispatch_pending_once(session, limit=100)
        assert summary["celery_available"] is False
        assert summary["pending"] >= 1
        outbox = next(item for item in session.query(dispatch_module.JobOutbox).all() if item.job_id == job.id)
        assert outbox.status == "PENDING"
        assert outbox.attempts == 1


def test_dispatch_can_target_one_job_and_explicit_queue(monkeypatch: pytest.MonkeyPatch):
    first = make_job()
    target = make_job()
    with SessionLocal.begin() as session:
        enqueue_job(session, session.get(AnalysisJob, first.id))
        enqueue_job(session, session.get(AnalysisJob, target.id))
    dispatched: list[tuple[str, str, str]] = []
    monkeypatch.setattr(dispatch_module, "celery_available", lambda: True)
    monkeypatch.setattr(
        dispatch_module,
        "dispatch_task",
        lambda job_id, *, task_id=None, queue="aqua-research": dispatched.append((job_id, str(task_id), queue)) or str(task_id),
    )
    with SessionLocal() as session:
        summary = dispatch_pending_once(session, limit=1, job_id=target.id, queue="p14-aqua-research")
        target_outbox = session.scalar(dispatch_module.select(dispatch_module.JobOutbox).where(dispatch_module.JobOutbox.job_id == target.id))
        first_outbox = session.scalar(dispatch_module.select(dispatch_module.JobOutbox).where(dispatch_module.JobOutbox.job_id == first.id))
    assert summary["dispatched"] == 1
    assert summary["queue"] == "p14-aqua-research"
    assert dispatched == [(target.id, target_outbox.id, "p14-aqua-research")]
    assert target_outbox.status == "DISPATCHED"
    assert first_outbox.status == "PENDING"


def test_broker_probe_is_fail_closed_and_does_not_dispatch(monkeypatch: pytest.MonkeyPatch):
    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def ensure_connection(self, **_kwargs):
            return None

    class FakeApp:
        def connection_for_read(self):
            return FakeConnection()

    original_url = settings.celery_broker_url
    object.__setattr__(settings, "celery_broker_url", "amqp://test-broker/vhost")
    monkeypatch.setattr(celery_module, "celery_app", FakeApp())
    assert celery_module.broker_connected() is True

    class BrokenConnection(FakeConnection):
        def ensure_connection(self, **_kwargs):
            raise ConnectionError("broker unavailable")

    monkeypatch.setattr(celery_module, "celery_app", type("BrokenApp", (), {"connection_for_read": lambda _self: BrokenConnection()})())
    assert celery_module.broker_connected() is False
    object.__setattr__(settings, "celery_broker_url", original_url)


def test_scheduler_lease_is_single_holder_and_outbox_dispatch_is_separate(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(dispatch_module, "celery_available", lambda: False)
    with SessionLocal() as session:
        assert acquire_lease(session, name="p3-test-lease", holder_id="holder-a", lease_seconds=60) is True
        assert acquire_lease(session, name="p3-test-lease", holder_id="holder-b", lease_seconds=60) is False
    with SessionLocal() as session:
        result = scheduler_once(session, holder_id="holder-a", force=True)
        assert result["status"] == "LEADER_ACTIVE"
        assert result["leader"] is True


def test_watchdog_fail_closes_stale_running_job():
    job = make_job(status="RUNNING", heartbeat_at="2020-01-01T00:00:00+00:00")
    with SessionLocal() as session:
        result = watchdog_once(session, timeout_seconds=1)
        refreshed = session.get(AnalysisJob, job.id)
        assert result["stale_failed"] >= 1
        assert refreshed.status == "FAILED"
        assert refreshed.result_json["scientific_release"] is False
        assert "WATCHDOG_STALE" in refreshed.error_message
