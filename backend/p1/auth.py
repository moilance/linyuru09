from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any, Optional

from fastapi import Header, HTTPException

from .config import settings


ROLES = {"viewer", "importer", "qc_reviewer", "analyst", "pi", "system_admin"}
CAPABILITIES = {
    "viewer": {"read"},
    "importer": {"read", "import"},
    "qc_reviewer": {"read", "import", "qc"},
    "analyst": {"read", "jobs"},
    "pi": {"read", "qc", "jobs", "freeze"},
    "system_admin": {"read", "import", "qc", "jobs", "freeze", "admin"},
}


@dataclass(frozen=True)
class Principal:
    user_id: str
    role: str
    project_id: str
    farm_id: Optional[str] = None

    def can(self, capability: str) -> bool:
        return capability in CAPABILITIES.get(self.role, set())


def get_principal(
    x_user_id: Optional[str] = Header(default=None),
    x_role: Optional[str] = Header(default=None),
    x_project_id: Optional[str] = Header(default=None),
    x_farm_id: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> Principal:
    if settings.auth_mode == "oidc":
        from ..p4_oidc import OIDCVerificationError, decode_oidc_access_token, principal_fields

        try:
            claims = decode_oidc_access_token((authorization or "").removeprefix("Bearer ").strip())
            user_id, role, project_id, farm_id = principal_fields(claims)
        except OIDCVerificationError as exc:
            raise HTTPException(status_code=401, detail="OIDC Bearer token 無效或未具備必要 scope。") from exc
    elif settings.auth_mode == "jwt_hs256" or not settings.synthetic_mode:
        claims = decode_access_token(authorization)
        user_id = str(claims.get("sub", "")).strip()
        role = str(claims.get("role", "")).strip().lower()
        project_id = str(claims.get("project_id", "")).strip()
        farm_claim = claims.get("farm_id")
        farm_id = str(farm_claim).strip() if farm_claim else None
    elif settings.synthetic_mode:
        user_id = (x_user_id or "synthetic-user").strip()
        role = (x_role or "importer").strip().lower()
        project_id = (x_project_id or "SYNTHETIC-PROJECT").strip()
        farm_id = (x_farm_id or None)
    else:
        raise HTTPException(status_code=401, detail="需要正式 Bearer token。")
    if role not in ROLES:
        raise HTTPException(status_code=403, detail="不允許的角色。")
    if not user_id or not project_id:
        raise HTTPException(status_code=401, detail="缺少使用者或 project scope。")
    return Principal(user_id=user_id, role=role, project_id=project_id, farm_id=farm_id)


def require(principal: Principal, capability: str) -> None:
    if not principal.can(capability):
        raise HTTPException(status_code=403, detail=f"角色 {principal.role} 沒有 {capability} 權限。")


def require_role(principal: Principal, role: str) -> None:
    if principal.role != role:
        raise HTTPException(status_code=403, detail=f"只有 {role} 可以作出此研究審查決策。")


def check_project(principal: Principal, project_id: str) -> None:
    if principal.project_id != project_id:
        raise HTTPException(status_code=404, detail="資源不存在或不在目前 project scope。")


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + ("=" * (-len(value) % 4)))


def mint_access_token(*, user_id: str, role: str, project_id: str, farm_id: Optional[str] = None, expires_in: int = 3600) -> str:
    """Create a local HS256 token for integration tests and controlled dev setup."""
    if not settings.jwt_hs256_secret:
        raise RuntimeError("HS256 test secret is not configured; use the formal OIDC IdP in production.")
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload: dict[str, Any] = {
        "sub": user_id, "role": role, "project_id": project_id,
        "iss": settings.jwt_issuer, "aud": settings.jwt_audience,
        "iat": now, "exp": now + expires_in,
    }
    if farm_id:
        payload["farm_id"] = farm_id
    encoded_header = _b64(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    encoded_payload = _b64(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
    signature = hmac.new(settings.jwt_hs256_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{encoded_header}.{encoded_payload}.{_b64(signature)}"


def decode_access_token(authorization: Optional[str]) -> dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="需要 Bearer access token。")
    token = authorization[7:].strip()
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="access token 格式無效。")
    try:
        header = json.loads(_unb64(parts[0]).decode("utf-8"))
        claims = json.loads(_unb64(parts[1]).decode("utf-8"))
        supplied_signature = _unb64(parts[2])
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=401, detail="access token 無法解析。") from exc
    if header.get("alg") != "HS256" or header.get("typ") != "JWT":
        raise HTTPException(status_code=401, detail="access token 演算法不允許。")
    signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
    if not settings.jwt_hs256_secret:
        raise HTTPException(status_code=401, detail="HS256 is disabled; use OIDC Bearer token。")
    expected_signature = hmac.new(settings.jwt_hs256_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(supplied_signature, expected_signature):
        raise HTTPException(status_code=401, detail="access token 簽章無效。")
    if claims.get("iss") != settings.jwt_issuer or claims.get("aud") != settings.jwt_audience:
        raise HTTPException(status_code=401, detail="access token issuer 或 audience 不符。")
    if not isinstance(claims.get("exp"), (int, float)) or int(claims["exp"]) <= int(time.time()):
        raise HTTPException(status_code=401, detail="access token 已過期。")
    return claims

