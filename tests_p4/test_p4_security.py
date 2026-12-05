from __future__ import annotations

import os
import subprocess
import sys
import time
import types
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from cryptography.hazmat.primitives.asymmetric import rsa


os.environ.setdefault("SYNTHETIC_MODE", "true")
os.environ.setdefault("AUTH_MODE", "synthetic_headers")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{Path('/private/tmp') / 'p4_security.sqlite3'}")

from backend.p1.config import settings  # noqa: E402
from backend.p1_app import app  # noqa: E402
from backend.p4_secrets import load_secret_values  # noqa: E402
from run_p4_backup import create_backup  # noqa: E402
import backend.p4_oidc as p4_oidc  # noqa: E402


def test_production_rejects_hs256_and_env_secrets():
    env = os.environ.copy()
    env.update(
        {
            "SYNTHETIC_MODE": "false",
            "AUTH_MODE": "jwt_hs256",
            "SECRET_PROVIDER": "env",
            "DATABASE_URL": "postgresql+psycopg://runtime:secret@db/aqua_research",
            "CELERY_BROKER_URL": "amqp://runtime:secret@broker:5672//",
            "METRICS_AUTH_TOKEN": "test-metrics-token",
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", "import backend.p1.config"],
        cwd=Path(__file__).parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "AUTH_MODE=oidc" in result.stderr


def test_production_requires_secret_manager_secret_id():
    env = os.environ.copy()
    env.update({"SYNTHETIC_MODE": "false", "SECRET_PROVIDER": "aws_secrets_manager"})
    env.pop("SECRET_MANAGER_SECRET_ID", None)
    result = subprocess.run(
        [sys.executable, "-c", "import backend.p1.config"],
        cwd=Path(__file__).parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "SECRET_MANAGER_SECRET_ID" in result.stderr


def test_production_rejects_local_secret_file_provider(tmp_path: Path):
    secret_file = tmp_path / "local-secrets.json"
    secret_file.write_text(
        '{"DATABASE_URL":"postgresql://runtime@db/aqua","CELERY_BROKER_URL":"amqp://runtime@broker/aqua",'
        '"METRICS_AUTH_TOKEN":"local-only"}',
        encoding="utf-8",
    )
    env = os.environ.copy()
    env.update(
        {
            "SYNTHETIC_MODE": "false",
            "SECRET_PROVIDER": "local_file",
            "LOCAL_SECRET_FILE": str(secret_file),
            "AUTH_MODE": "oidc",
            "OIDC_ISSUER_URL": "https://idp.example.test",
            "OIDC_JWKS_URL": "https://idp.example.test/jwks",
            "OIDC_AUDIENCE": "aqua-research-api",
            "P4_BACKUP_ENCRYPTION_REQUIRED": "true",
            "P1_ALLOWED_ORIGINS": "https://app.example.test",
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", "import backend.p1.config"],
        cwd=Path(__file__).parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "SECRET_PROVIDER=aws_secrets_manager" in result.stderr


def test_local_secret_file_values_support_rotation(tmp_path: Path):
    secret_file = tmp_path / "local-secrets.json"
    secret_file.write_text('{"METRICS_AUTH_TOKEN":"v1"}', encoding="utf-8")
    assert load_secret_values("local_file", local_file=str(secret_file))["METRICS_AUTH_TOKEN"] == "v1"
    secret_file.write_text('{"METRICS_AUTH_TOKEN":"v2"}', encoding="utf-8")
    assert load_secret_values("local_file", local_file=str(secret_file))["METRICS_AUTH_TOKEN"] == "v2"


def test_aws_secret_manager_json_payload_is_loaded_without_logging(monkeypatch: pytest.MonkeyPatch):
    class FakeClient:
        def get_secret_value(self, *, SecretId: str):
            assert SecretId == "p4/test/runtime"
            return {"SecretString": '{"DATABASE_URL":"postgresql://runtime@db/aqua","METRICS_AUTH_TOKEN":"redacted-test"}'}

    fake_boto3 = types.SimpleNamespace(client=lambda service_name, region_name=None: FakeClient())
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    values = load_secret_values("aws_secrets_manager", secret_id="p4/test/runtime", region="ap-northeast-1")
    assert values == {"DATABASE_URL": "postgresql://runtime@db/aqua", "METRICS_AUTH_TOKEN": "redacted-test"}


def test_oidc_rs256_claims_are_verified(monkeypatch: pytest.MonkeyPatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class FakeSigningKey:
        key = private_key.public_key()

    class FakeJWKClient:
        def get_signing_key_from_jwt(self, token: str):
            return FakeSigningKey()

    monkeypatch.setattr(p4_oidc, "_client", lambda: FakeJWKClient())
    object.__setattr__(settings, "oidc_issuer_url", "https://idp.example.test")
    object.__setattr__(settings, "oidc_jwks_url", "https://idp.example.test/.well-known/jwks.json")
    object.__setattr__(settings, "oidc_audience", "aqua-research-api")
    object.__setattr__(settings, "oidc_role_claim", "roles")
    object.__setattr__(settings, "oidc_project_claim", "project_id")
    object.__setattr__(settings, "oidc_farm_claim", "farm_id")
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": "oidc-user",
            "roles": ["analyst"],
            "project_id": "PROJECT-OIDC-1",
            "farm_id": "FARM-1",
            "iss": "https://idp.example.test",
            "aud": "aqua-research-api",
            "iat": now,
            "exp": now + 300,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )
    claims = p4_oidc.decode_oidc_access_token(token)
    assert p4_oidc.principal_fields(claims) == ("oidc-user", "analyst", "PROJECT-OIDC-1", "FARM-1")


def test_metrics_endpoint_and_release_lock():
    with TestClient(app) as client:
        response = client.get("/metrics")
    assert response.status_code == 200
    assert "aqua_scientific_release_lock 1.0" in response.text


def test_operations_status_exposes_project_scoped_runtime_state():
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/operations/status",
            headers={"X-User-ID": "ops-test", "X-Role": "viewer", "X-Project-ID": "SYNTHETIC-PROJECT"},
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["scope"] == "SYNTHETIC-PROJECT"
    assert payload["release"] == {
        "origin": "SYNTHETIC_ONLY",
        "scientific_release": False,
        "prediction_release": False,
        "locked": True,
        "metric": "aqua_scientific_release_lock",
    }
    assert payload["health"]["p4"]["scientific_release_locked"] is True
    assert "PENDING" in payload["outbox"]["by_status"]


def test_backup_fails_closed_on_sqlite(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    original = settings.database_url
    object.__setattr__(settings, "database_url", "sqlite:////private/tmp/p4_backup_not_postgres.sqlite3")
    try:
        with pytest.raises(RuntimeError, match="requires PostgreSQL"):
            create_backup(tmp_path)
    finally:
        object.__setattr__(settings, "database_url", original)
