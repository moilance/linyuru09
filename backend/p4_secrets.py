"""P4 secret resolution with an explicit production fail-closed path."""

from __future__ import annotations

import base64
import json
import os
from typing import Any


class SecretResolutionError(RuntimeError):
    """Raised when production secrets cannot be resolved safely."""


def _decode_secret_binary(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8")
    if isinstance(value, str):
        return value
    if value is None:
        raise SecretResolutionError("Secret Manager returned no secret payload.")
    return base64.b64decode(value).decode("utf-8")


def load_secret_values(
    provider: str,
    *,
    secret_id: str | None = None,
    region: str | None = None,
    local_file: str | None = None,
) -> dict[str, str]:
    """Load a JSON key/value secret without logging its contents.

    `env` deliberately returns an empty mapping because environment resolution
    happens per setting. `local_file` is a development-only JSON file provider;
    production configuration rejects it and requires AWS Secrets Manager.
    """
    normalized = provider.strip().lower()
    if normalized == "env":
        return {}
    if normalized == "local_file":
        if not local_file:
            raise SecretResolutionError("LOCAL_SECRET_FILE is required for the local_file provider.")
        try:
            with open(local_file, "r", encoding="utf-8") as handle:
                raw = handle.read()
        except OSError as exc:
            raise SecretResolutionError(f"Local secret file could not be read: {local_file}") from exc
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise SecretResolutionError("Local secret file must be a JSON object.") from exc
        if not isinstance(payload, dict):
            raise SecretResolutionError("Local secret file must be a JSON object.")
        return _stringify_values(payload)
    if normalized != "aws_secrets_manager":
        raise SecretResolutionError(f"Unsupported secret provider: {provider}")
    if not secret_id:
        raise SecretResolutionError("SECRET_MANAGER_SECRET_ID is required for AWS Secrets Manager.")
    try:
        import boto3
    except ImportError as exc:  # pragma: no cover - exercised in minimal installs
        raise SecretResolutionError("boto3 is required for AWS Secrets Manager.") from exc
    client = boto3.client("secretsmanager", region_name=region or None)
    response = client.get_secret_value(SecretId=secret_id)
    raw = response.get("SecretString")
    if raw is None:
        raw = _decode_secret_binary(response.get("SecretBinary"))
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise SecretResolutionError("AWS secret must be a JSON object.") from exc
    if not isinstance(payload, dict):
        raise SecretResolutionError("AWS secret must be a JSON object.")
    return _stringify_values(payload)


def _stringify_values(payload: dict[str, Any]) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in payload.items():
        if value is None:
            continue
        if isinstance(value, (dict, list)):
            values[str(key)] = json.dumps(value, ensure_ascii=False)
        else:
            values[str(key)] = str(value)
    return values


def secret_value(values: dict[str, str], name: str, *, default: str | None = None, required: bool = False) -> str | None:
    candidates = (name, name.lower(), name.upper())
    value = next((values.get(candidate) for candidate in candidates if values.get(candidate) is not None), None)
    if value is None and required:
        raise SecretResolutionError(f"Required secret is missing: {name}")
    return value if value is not None else default
