"""Generate ignored local OIDC realm and browser-test credentials.

Passwords are supplied through AQUA_E2E_TEST_PASSWORD or generated with the
system CSPRNG. The generated realm and fixture file are ignored by git.
"""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "local-oidc" / "aqua-local-realm.template.json"
REALM_OUTPUT = ROOT / "local-oidc" / "aqua-local-realm.json"
FIXTURE_OUTPUT = ROOT / "storage" / "local_test_fixtures" / "role-fixtures.json"

ROLE_FIXTURES = [
    {"role": "viewer", "username": "local-viewer-other-project", "projectId": "OTHER-PROJECT", "canImport": False, "allowedCapabilityCount": 1, "heroAction": "查看收件"},
    {"role": "importer", "username": "local-importer", "projectId": "SYNTHETIC-PROJECT", "canImport": True, "allowedCapabilityCount": 2, "heroAction": "開始收件"},
    {"role": "analyst", "username": "local-analyst", "projectId": "SYNTHETIC-PROJECT", "canImport": False, "allowedCapabilityCount": 2, "heroAction": "查看收件"},
    {"role": "pi", "username": "local-pi", "projectId": "SYNTHETIC-PROJECT", "canImport": False, "allowedCapabilityCount": 4, "heroAction": "查看收件"},
    {"role": "qc_reviewer", "username": "local-qc-reviewer", "projectId": "SYNTHETIC-PROJECT", "canImport": True, "allowedCapabilityCount": 3, "heroAction": "開始收件"},
    {"role": "system_admin", "username": "local-system-admin", "projectId": "SYNTHETIC-PROJECT", "canImport": True, "allowedCapabilityCount": 6, "heroAction": "開始收件"},
]


def generate(password: str | None = None) -> Path:
    test_password = password or os.getenv("AQUA_E2E_TEST_PASSWORD") or secrets.token_urlsafe(24)
    if len(test_password) < 16:
        raise ValueError("AQUA_E2E_TEST_PASSWORD must contain at least 16 characters")

    realm = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    for user in realm["users"]:
        user["credentials"][0]["value"] = test_password

    FIXTURE_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    REALM_OUTPUT.write_text(json.dumps(realm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    fixtures = [dict(item, password=test_password) for item in ROLE_FIXTURES]
    FIXTURE_OUTPUT.write_text(json.dumps(fixtures, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return FIXTURE_OUTPUT


if __name__ == "__main__":
    path = generate()
    print(json.dumps({"status": "generated", "fixture": str(path), "realm": str(REALM_OUTPUT)}))
