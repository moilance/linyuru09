from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from ..p4_secrets import SecretResolutionError, load_secret_values, secret_value


ROOT = Path(__file__).resolve().parents[2]


def _flag(name: str, default: bool) -> bool:
    return os.getenv(name, "true" if default else "false").lower() in {"1", "true", "yes"}


_SYNTHETIC_MODE = _flag("SYNTHETIC_MODE", True)
_SECRET_PROVIDER = os.getenv("SECRET_PROVIDER", "env" if _SYNTHETIC_MODE else "aws_secrets_manager").strip().lower()
_LOCAL_SECRET_FILE = os.getenv("LOCAL_SECRET_FILE")
try:
    _SECRET_VALUES = load_secret_values(
        _SECRET_PROVIDER,
        secret_id=os.getenv("SECRET_MANAGER_SECRET_ID"),
        region=os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION"),
        local_file=_LOCAL_SECRET_FILE,
    )
except SecretResolutionError:
    # Do not hide a production configuration error. Synthetic local mode keeps
    # the existing self-contained test experience.
    if not _SYNTHETIC_MODE:
        raise
    _SECRET_VALUES = {}


def _secret(name: str, *, default: str | None = None, required: bool = False) -> str | None:
    if _SECRET_PROVIDER in {"aws_secrets_manager", "local_file"}:
        return secret_value(_SECRET_VALUES, name, default=default, required=required)
    if required and not os.getenv(name):
        raise SecretResolutionError(f"Required secret is missing from environment: {name}")
    return os.getenv(name, default)


def _validate_production(
    *,
    synthetic_mode: bool,
    auth_mode: str,
    secret_provider: str,
    database_url: str,
    celery_broker_url: str,
    oidc_issuer_url: str,
    oidc_jwks_url: str,
    oidc_audience: str,
    metrics_auth_token: str | None,
    celery_task_always_eager: bool,
    backup_encryption_required: bool,
    allowed_origins: tuple[str, ...],
) -> None:
    if synthetic_mode:
        return
    if auth_mode != "oidc":
        raise RuntimeError("P4 production requires AUTH_MODE=oidc; HS256 is test-only.")
    if secret_provider != "aws_secrets_manager":
        raise RuntimeError("P4 production requires SECRET_PROVIDER=aws_secrets_manager.")
    if not database_url.startswith("postgresql"):
        raise RuntimeError("P4 production requires a PostgreSQL DATABASE_URL from Secret Manager.")
    if not celery_broker_url:
        raise RuntimeError("P4 production requires CELERY_BROKER_URL from Secret Manager.")
    if not oidc_issuer_url or not oidc_jwks_url or not oidc_audience:
        raise RuntimeError("P4 production requires OIDC issuer, JWKS URL and audience.")
    if not oidc_issuer_url.startswith("https://") or not oidc_jwks_url.startswith("https://"):
        raise RuntimeError("P4 production requires HTTPS OIDC issuer and JWKS endpoints.")
    if not metrics_auth_token:
        raise RuntimeError("P4 production requires a metrics auth token from Secret Manager.")
    if celery_task_always_eager:
        raise RuntimeError("CELERY_TASK_ALWAYS_EAGER must be false in production.")
    if not backup_encryption_required:
        raise RuntimeError("P4 production requires encrypted backup export.")
    if not allowed_origins or "*" in allowed_origins:
        raise RuntimeError("P4 production requires an explicit non-wildcard CORS allow-list.")


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv(
        "DATABASE_URL",
        _secret("DATABASE_URL", default=f"sqlite:///{(ROOT / 'p1_platform.sqlite3').as_posix()}", required=not _SYNTHETIC_MODE) or "",
    )
    upload_dir: Path = Path(os.getenv("P1_UPLOAD_DIR", str(ROOT / "storage" / "p1_uploads")))
    research_output_dir: Path = Path(os.getenv("P2_OUTPUT_DIR", str(ROOT / "storage" / "p2_runs")))
    max_upload_bytes: int = int(os.getenv("P1_MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
    synthetic_mode: bool = _SYNTHETIC_MODE
    auth_mode: str = os.getenv("AUTH_MODE", "synthetic_headers" if _SYNTHETIC_MODE else "oidc")
    secret_provider: str = _SECRET_PROVIDER
    secret_manager_secret_id_configured: bool = bool(os.getenv("SECRET_MANAGER_SECRET_ID"))
    local_secret_file_configured: bool = bool(_LOCAL_SECRET_FILE)
    # HS256 is test-only. It must be injected explicitly; there is no public
    # development fallback that could be copied into a real deployment.
    jwt_hs256_secret: str | None = _secret("JWT_HS256_SECRET", default=None, required=False)
    jwt_issuer: str = os.getenv("JWT_ISSUER", "aqua-research-platform")
    jwt_audience: str = os.getenv("JWT_AUDIENCE", "aqua-research-api")
    oidc_issuer_url: str = os.getenv("OIDC_ISSUER_URL", "")
    oidc_jwks_url: str = os.getenv("OIDC_JWKS_URL", "")
    oidc_audience: str = os.getenv("OIDC_AUDIENCE", os.getenv("JWT_AUDIENCE", ""))
    oidc_role_claim: str = os.getenv("OIDC_ROLE_CLAIM", "roles")
    oidc_project_claim: str = os.getenv("OIDC_PROJECT_CLAIM", "project_id")
    oidc_farm_claim: str = os.getenv("OIDC_FARM_CLAIM", "farm_id")
    oidc_jwks_cache_seconds: int = int(os.getenv("OIDC_JWKS_CACHE_SECONDS", "300"))
    oidc_clock_skew_seconds: int = int(os.getenv("OIDC_CLOCK_SKEW_SECONDS", "30"))
    celery_broker_url: str = _secret("CELERY_BROKER_URL", default=None, required=not _SYNTHETIC_MODE) or ""
    celery_result_backend: str = _secret("CELERY_RESULT_BACKEND", default="rpc://", required=False) or ""
    celery_task_always_eager: bool = os.getenv("CELERY_TASK_ALWAYS_EAGER", "false").lower() in {"1", "true", "yes"}
    scheduler_enabled: bool = os.getenv("P3_SCHEDULER_ENABLED", "false").lower() in {"1", "true", "yes"}
    scheduler_lease_seconds: int = int(os.getenv("P3_SCHEDULER_LEASE_SECONDS", "30"))
    watchdog_timeout_seconds: int = int(os.getenv("P3_WATCHDOG_TIMEOUT_SECONDS", "900"))
    max_dispatch_attempts: int = max(1, min(int(os.getenv("P35_MAX_DISPATCH_ATTEMPTS", "5")), 20))
    service_name: str = os.getenv("P3_SERVICE_NAME", "aqua-research-api")
    metrics_auth_token: str | None = _secret("METRICS_AUTH_TOKEN", default=None, required=not _SYNTHETIC_MODE)
    security_headers_enabled: bool = _flag("P4_SECURITY_HEADERS_ENABLED", not _SYNTHETIC_MODE)
    hsts_enabled: bool = _flag("P4_HSTS_ENABLED", False)
    backup_dir: Path = Path(os.getenv("P4_BACKUP_DIR", str(ROOT / "storage" / "backups")))
    backup_encryption_required: bool = _flag("P4_BACKUP_ENCRYPTION_REQUIRED", not _SYNTHETIC_MODE)
    allowed_origins: tuple[str, ...] = tuple(
        x.strip() for x in os.getenv("P1_ALLOWED_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173").split(",") if x.strip()
    )


settings = Settings()
_validate_production(
    synthetic_mode=settings.synthetic_mode,
    auth_mode=settings.auth_mode,
    secret_provider=settings.secret_provider,
    database_url=settings.database_url,
    celery_broker_url=settings.celery_broker_url,
    oidc_issuer_url=settings.oidc_issuer_url,
    oidc_jwks_url=settings.oidc_jwks_url,
    oidc_audience=settings.oidc_audience,
    metrics_auth_token=settings.metrics_auth_token,
    celery_task_always_eager=settings.celery_task_always_eager,
    backup_encryption_required=settings.backup_encryption_required,
    allowed_origins=settings.allowed_origins,
)
settings.upload_dir.mkdir(parents=True, exist_ok=True)
settings.research_output_dir.mkdir(parents=True, exist_ok=True)
settings.backup_dir.mkdir(parents=True, exist_ok=True)

