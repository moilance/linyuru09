"""Run the zero-cost local OIDC acceptance drill.

This script deliberately targets a local Keycloak realm and a local FastAPI
process. It is not a production or cloud acceptance test. It writes only
ignored local secret fixtures and prints hashes/statuses, never secret values.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parent
KEYCLOAK_BASE = os.getenv("LOCAL_OIDC_BASE_URL", "http://127.0.0.1:8080")
REALM = "aqua-local"
API_BASE = os.getenv("LOCAL_OIDC_API_URL", "http://127.0.0.1:8001")
CLIENT_ID = "aqua-research-api"
SECRET_FILE = ROOT / "local-oidc" / "local-secrets.json"
LOCAL_DB = ROOT / "storage" / "local_oidc" / "p1_platform.sqlite3"
FIXTURE_FILE = Path(os.getenv("AQUA_E2E_FIXTURE_FILE", ROOT / "storage" / "local_test_fixtures" / "role-fixtures.json"))


def _request(url: str, *, method: str = "GET", data: bytes | None = None, headers: dict[str, str] | None = None) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _wait(url: str, *, expected: int = 200, timeout: int = 90) -> None:
    deadline = time.time() + timeout
    last_error = "unknown"
    while time.time() < deadline:
        try:
            status, _ = _request(url)
            if status == expected:
                return
            last_error = f"HTTP {status}"
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = str(exc)
        time.sleep(1)
    raise RuntimeError(f"Timed out waiting for {url}: {last_error}")


def _token(username: str, password: str) -> str:
    endpoint = f"{KEYCLOAK_BASE}/realms/{REALM}/protocol/openid-connect/token"
    body = urllib.parse.urlencode(
        {
            "grant_type": "password",
            "client_id": CLIENT_ID,
            "username": username,
            "password": password,
            "scope": "openid profile",
        }
    ).encode()
    status, raw = _request(endpoint, method="POST", data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    if status != 200:
        raise RuntimeError(f"Keycloak token request failed for {username}: HTTP {status} {raw.decode(errors='replace')}")
    return str(json.loads(raw)["access_token"])


def _api(path: str, token: str, *, method: str = "GET", data: bytes | None = None, headers: dict[str, str] | None = None) -> tuple[int, dict]:
    merged = {"Authorization": f"Bearer {token}"}
    merged.update(headers or {})
    status, raw = _request(f"{API_BASE}{path}", method=method, data=data, headers=merged)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = {"raw": raw.decode(errors="replace")}
    return status, payload


def _multipart_csv(token: str, filename: str = "local-oidc.csv") -> tuple[int, dict]:
    boundary = "----aqua-local-oidc-boundary"
    csv_bytes = b"observed_at,temperature,do\n2026-12-05T00:00:00Z,28.1,6.4\n"
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\nContent-Type: text/csv\r\n\r\n".encode(),
        csv_bytes,
        f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"purpose\"\r\n\r\nmonitoring".encode(),
        f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"project_id\"\r\n\r\nSYNTHETIC-PROJECT".encode(),
        f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"farm_id\"\r\n\r\nSYN-FARM-01".encode(),
        f"\r\n--{boundary}--\r\n".encode(),
    ]
    return _api(
        "/api/v1/imports/preflight",
        token,
        method="POST",
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )


def _write_secret(version: str) -> None:
    SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "DATABASE_URL": f"sqlite:///{LOCAL_DB}",
        "CELERY_BROKER_URL": "amqp://127.0.0.1:5672//",
        "CELERY_RESULT_BACKEND": "rpc://",
        "METRICS_AUTH_TOKEN": secrets.token_urlsafe(32),
    }
    SECRET_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _load_fixtures() -> dict[str, dict[str, str]]:
    if not FIXTURE_FILE.exists():
        raise RuntimeError(
            f"Missing generated OIDC fixture: {FIXTURE_FILE}. "
            "Run .venv/bin/python scripts/generate_local_oidc_fixtures.py first."
        )
    rows = json.loads(FIXTURE_FILE.read_text(encoding="utf-8"))
    return {str(row["role"]): row for row in rows}


def _loaded_secret_fingerprint() -> str:
    env = os.environ.copy()
    env.update(
        {
            "SYNTHETIC_MODE": "true",
            "AUTH_MODE": "oidc",
            "SECRET_PROVIDER": "local_file",
            "LOCAL_SECRET_FILE": str(SECRET_FILE),
            "OIDC_ISSUER_URL": f"{KEYCLOAK_BASE}/realms/{REALM}",
            "OIDC_JWKS_URL": f"{KEYCLOAK_BASE}/realms/{REALM}/protocol/openid-connect/certs",
            "OIDC_AUDIENCE": CLIENT_ID,
        }
    )
    code = "import hashlib; from backend.p1.config import settings; print(hashlib.sha256((settings.metrics_auth_token or '').encode()).hexdigest())"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def main() -> int:
    # The realm discovery endpoint proves the local IdP is reachable and also
    # supplies the exact issuer/JWKS endpoints used by the API process.
    issuer = f"{KEYCLOAK_BASE}/realms/{REALM}"
    jwks = f"{issuer}/protocol/openid-connect/certs"
    discovery = f"{issuer}/.well-known/openid-configuration"
    _wait(discovery)
    fixtures = _load_fixtures()

    _write_secret("v1")
    first_fingerprint = _loaded_secret_fingerprint()
    _write_secret("v2")
    second_fingerprint = _loaded_secret_fingerprint()
    if first_fingerprint == second_fingerprint:
        raise AssertionError("local secret rotation did not change the loaded fingerprint")

    api_env = os.environ.copy()
    api_env.update(
        {
            "SYNTHETIC_MODE": "true",
            "AUTH_MODE": "oidc",
            "SECRET_PROVIDER": "local_file",
            "LOCAL_SECRET_FILE": str(SECRET_FILE),
            "OIDC_ISSUER_URL": issuer,
            "OIDC_JWKS_URL": jwks,
            "OIDC_AUDIENCE": CLIENT_ID,
            "OIDC_ROLE_CLAIM": "roles",
            "OIDC_PROJECT_CLAIM": "project_id",
            "OIDC_FARM_CLAIM": "farm_id",
            "P1_UPLOAD_DIR": str(ROOT / "storage" / "local_oidc" / "uploads"),
            "P2_OUTPUT_DIR": str(ROOT / "storage" / "local_oidc" / "runs"),
            "P4_BACKUP_DIR": str(ROOT / "storage" / "local_oidc" / "backups"),
            "P4_SECURITY_HEADERS_ENABLED": "true",
        }
    )
    api_process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.p1_app:app", "--host", "127.0.0.1", "--port", "8001"],
        cwd=ROOT,
        env=api_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait(f"{API_BASE}/docs")
        importer_fixture = fixtures["importer"]
        analyst_fixture = fixtures["analyst"]
        other_project_fixture = fixtures["viewer"]
        importer = _token(importer_fixture["username"], importer_fixture["password"])
        analyst = _token(analyst_fixture["username"], analyst_fixture["password"])
        other_project = _token(other_project_fixture["username"], other_project_fixture["password"])

        status, me = _api("/api/v1/me", importer)
        assert status == 200 and me["role"] == "importer" and me["project_id"] == "SYNTHETIC-PROJECT"

        status, denied = _api("/api/v1/me", importer[:-1] + ("a" if importer[-1] != "a" else "b"))
        assert status == 401, denied

        status, _ = _multipart_csv(analyst)
        assert status == 403, "analyst must not import data"

        status, preflight = _multipart_csv(importer)
        assert status == 200, preflight
        import_id = preflight["import"]["id"]

        status, visible = _api("/api/v1/imports", importer)
        assert status == 200 and any(item["id"] == import_id for item in visible), {
            "status": status,
            "import_id": import_id,
            "preflight_project_id": preflight.get("import", {}).get("project_id"),
            "principal_project_id": me.get("project_id"),
            "visible_count": len(visible) if isinstance(visible, list) else None,
        }

        status, hidden = _api(f"/api/v1/imports/{import_id}", other_project)
        assert status == 404, hidden

        status, health = _api("/api/v1/health", importer)
        assert status == 200
        assert health["p4"]["auth_mode"] == "oidc"
        assert health["p4"]["secret_provider"] == "local_file"
        assert health["p4"]["scientific_release_locked"] is True

        evidence = {
            "status": "PASS",
            "scope": "LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE",
            "issuer": issuer,
            "jwks_url": jwks,
            "audience": CLIENT_ID,
            "tests": {
                "keycloak_discovery": "PASS",
                "rs256_bearer_login": "PASS",
                "tampered_token_rejected": "PASS",
                "analyst_import_denied": "PASS",
                "importer_preflight_accepted": "PASS",
                "cross_project_detail_hidden": "PASS",
                "secret_rotation": "PASS",
                "scientific_release_lock": "PASS",
            },
            "secret_fingerprints": {"v1_sha256": first_fingerprint, "v2_sha256": second_fingerprint},
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        evidence_path = ROOT / "docs" / "p4_local_oidc_acceptance_20261205.json"
        evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "PASS", "evidence": str(evidence_path), "secret_rotation": "PASS", "release_locked": True}, ensure_ascii=False))
        return 0
    finally:
        api_process.terminate()
        try:
            api_process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            api_process.kill()


if __name__ == "__main__":
    raise SystemExit(main())
