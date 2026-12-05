from __future__ import annotations

import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient


os.environ["SYNTHETIC_MODE"] = "true"
os.environ["AUTH_MODE"] = "synthetic_headers"
os.environ["DATABASE_URL"] = f"sqlite:////private/tmp/p7_release_gate_{uuid.uuid4().hex}.db"

from backend.p1.app import app  # noqa: E402
from backend.p1.db import AnalysisJob, ReviewDecision, SessionLocal, Snapshot, init_schema, new_id, now_iso  # noqa: E402
from backend.p7_release_gate import evaluate_deployment_preflight, evaluate_release_gate  # noqa: E402


ANALYST = {"X-User-ID": "analyst-p7", "X-Role": "analyst", "X-Project-ID": "SYNTHETIC-PROJECT"}
PI = {"X-User-ID": "pi-p7", "X-Role": "pi", "X-Project-ID": "SYNTHETIC-PROJECT"}
OTHER = {"X-User-ID": "other-p7", "X-Role": "viewer", "X-Project-ID": "OTHER-PROJECT"}


def _result() -> dict:
    return {
        "origin": "SYNTHETIC_ONLY",
        "scientific_release": False,
        "prediction_release": False,
        "artifact_root": "storage/p2_runs/p7-fixture",
        "engine_entrypoint": "integrated.py demo",
        "verification": {"database_integrity": True, "checked_output_files": 5},
    }


def _job(*, project_id: str = "SYNTHETIC-PROJECT", result: dict | None = None) -> str:
    with SessionLocal.begin() as session:
        snapshot = Snapshot(
            id=new_id("snapshot"), project_id=project_id, name="P7 fixture", created_by="analyst-p7",
            created_at=now_iso(), status="FROZEN", manifest_json={"origin": "SYNTHETIC_ONLY"}, manifest_sha256="b" * 64,
        )
        job = AnalysisJob(
            id=new_id("job"), project_id=project_id, snapshot_id=snapshot.id, job_type="ml", status="SUCCEEDED",
            idempotency_key=new_id("idem"), parameters_json={}, created_by="analyst-p7", created_at=now_iso(),
            result_json=result or _result(),
        )
        session.add_all([snapshot, job])
        return job.id


@pytest.fixture(scope="module", autouse=True)
def schema() -> None:
    init_schema()


def test_synthetic_release_gate_is_blocked_even_after_pi_approve() -> None:
    job_id = _job()
    with SessionLocal.begin() as session:
        job = session.get(AnalysisJob, job_id)
        assert job is not None
        session.add(ReviewDecision(
            id=new_id("review"), project_id=job.project_id, job_id=job.id, decision="APPROVE",
            reason="Synthetic engineering review only.", reviewer_id="pi-p7", reviewer_role="pi",
            created_at=now_iso(), result_hash="c" * 64,
        ))
    config = SimpleNamespace(
        synthetic_mode=True, auth_mode="synthetic_headers", secret_provider="env", database_url="sqlite:///p7.db",
        celery_broker_url="", oidc_issuer_url="", oidc_jwks_url="", oidc_audience="", metrics_auth_token=None,
        celery_task_always_eager=False, backup_encryption_required=False, security_headers_enabled=False,
        allowed_origins=("http://localhost:5173",),
    )
    with SessionLocal() as session:
        job = session.get(AnalysisJob, job_id)
        reviews = list(session.query(ReviewDecision).filter(ReviewDecision.job_id == job_id).order_by(ReviewDecision.created_at))
    gate = evaluate_release_gate(job, reviews=reviews, history={"current_job_id": job_id}, config=config)
    assert gate["status"] == "BLOCKED"
    assert gate["can_publish"] is False
    assert "DATA_ORIGIN" in gate["blocking_codes"]
    assert "PRODUCTION_MODE" in gate["blocking_codes"]
    assert "PI_REVIEW" not in gate["blocking_codes"]


def test_release_gate_endpoint_is_project_scoped_and_read_only() -> None:
    job_id = _job()
    client = TestClient(app)
    response = client.get(f"/api/v1/analysis-jobs/{job_id}/release-gate", headers=ANALYST)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "BLOCKED"
    assert payload["release_state"] == "LOCKED"
    assert payload["can_publish"] is False
    assert payload["evaluated_at"]

    foreign = client.get(f"/api/v1/analysis-jobs/{job_id}/release-gate", headers=OTHER)
    assert foreign.status_code == 404


def test_deployment_preflight_blocks_local_configuration() -> None:
    result = evaluate_deployment_preflight({
        "SYNTHETIC_MODE": "true", "AUTH_MODE": "synthetic_headers", "SECRET_PROVIDER": "env",
        "DATABASE_URL": "sqlite:///local.db", "CELERY_TASK_ALWAYS_EAGER": "false",
    })
    assert result["status"] == "BLOCKED"
    assert result["ready_for_deployment"] is False
    assert {"SYNTHETIC_MODE_OFF", "AUTH_MODE", "SECRET_PROVIDER", "DATABASE_URL", "RLS_RUNTIME"}.issubset(result["blocking_codes"])


def test_deployment_preflight_requires_all_formal_evidence() -> None:
    result = evaluate_deployment_preflight({
        "SYNTHETIC_MODE": "false", "AUTH_MODE": "oidc", "SECRET_PROVIDER": "aws_secrets_manager",
        "SECRET_MANAGER_SECRET_ID": "aqua/prod/runtime", "DATABASE_URL": "postgresql+psycopg://runtime@db/aqua",
        "CELERY_BROKER_URL": "amqps://broker/aqua", "OIDC_ISSUER_URL": "https://idp.example/issuer",
        "OIDC_JWKS_URL": "https://idp.example/jwks", "OIDC_AUDIENCE": "aqua-research-api",
        "METRICS_AUTH_TOKEN": "injected", "CELERY_TASK_ALWAYS_EAGER": "false",
        "P4_BACKUP_ENCRYPTION_REQUIRED": "true", "P4_SECURITY_HEADERS_ENABLED": "true", "P4_HSTS_ENABLED": "true",
        "P1_ALLOWED_ORIGINS": "https://app.example", "P7_RLS_RUNTIME_VERIFIED": "true",
        "P7_BACKUP_RESTORE_VERIFIED": "true", "P7_MONITORING_ALERTS_VERIFIED": "true",
        "P7_FORMAL_DATA_CUTOVER_APPROVED": "true",
    })
    assert result["status"] == "READY"
    assert result["blocking_codes"] == []
    assert result["release_mutation"] == "disabled_in_p7"
