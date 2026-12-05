"""OIDC JWT verification against an IdP-managed JWKS endpoint."""

from __future__ import annotations

from typing import Any

import jwt
from jwt import PyJWKClient

from .p1.auth import ROLES
from .p1.config import settings


class OIDCVerificationError(ValueError):
    """Raised for invalid, expired, mis-scoped or unsupported OIDC tokens."""


_jwk_client: PyJWKClient | None = None


def _client() -> PyJWKClient:
    global _jwk_client
    if not settings.oidc_jwks_url:
        raise OIDCVerificationError("OIDC_JWKS_URL is not configured.")
    if _jwk_client is None:
        _jwk_client = PyJWKClient(
            settings.oidc_jwks_url,
            cache_jwk_set=True,
            lifespan=settings.oidc_jwks_cache_seconds,
        )
    return _jwk_client


def _role_from_claim(value: Any) -> str:
    values = value if isinstance(value, list) else [value]
    for candidate in values:
        role = str(candidate or "").strip().lower()
        if role in ROLES:
            return role
    raise OIDCVerificationError("OIDC token has no allowed role claim.")


def decode_oidc_access_token(token: str) -> dict[str, Any]:
    if not token:
        raise OIDCVerificationError("OIDC Bearer token is required.")
    try:
        header = jwt.get_unverified_header(token)
        algorithm = header.get("alg")
        if algorithm not in {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512"}:
            raise OIDCVerificationError("OIDC token algorithm is not allowed.")
        signing_key = _client().get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=[algorithm],
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer_url,
            leeway=settings.oidc_clock_skew_seconds,
            options={"require": ["sub", "iat", "exp"]},
        )
    except OIDCVerificationError:
        raise
    except Exception as exc:
        raise OIDCVerificationError("OIDC token verification failed.") from exc
    if not claims.get("sub"):
        raise OIDCVerificationError("OIDC token is missing sub.")
    project_id = str(claims.get(settings.oidc_project_claim, "")).strip()
    if not project_id:
        raise OIDCVerificationError("OIDC token is missing project scope.")
    # Validate the role here so callers cannot accidentally construct a
    # Principal with a claim that has no platform capability mapping.
    _role_from_claim(claims.get(settings.oidc_role_claim))
    return claims


def principal_fields(claims: dict[str, Any]) -> tuple[str, str, str, str | None]:
    role = _role_from_claim(claims.get(settings.oidc_role_claim))
    project_id = str(claims.get(settings.oidc_project_claim, "")).strip()
    farm_value = claims.get(settings.oidc_farm_claim)
    farm_id = str(farm_value).strip() if farm_value else None
    if not project_id:
        raise OIDCVerificationError("OIDC token is missing project scope.")
    return str(claims["sub"]), role, project_id, farm_id
