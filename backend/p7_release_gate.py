"""P7 research release gate and deployment preflight.

The release gate is deliberately read-only.  It evaluates evidence already
stored by the worker and PI review workflow; it never changes a job, review,
release flag, or publication state.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, Sequence


def _value(item: Any, name: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(name, default)
    return getattr(item, name, default)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check(code: str, label: str, passed: bool, *, actual: Any = None, required: Any = None, detail: str = "") -> dict[str, Any]:
    return {
        "code": code,
        "label": label,
        "status": "PASS" if passed else "BLOCKED",
        "actual": actual,
        "required": required,
        "detail": detail,
    }


def _production_security_checks(config: Any) -> list[dict[str, Any]]:
    """Return safe, non-secret deployment checks for the release gate."""

    synthetic = bool(_value(config, "synthetic_mode", True))
    auth_mode = str(_value(config, "auth_mode", ""))
    secret_provider = str(_value(config, "secret_provider", ""))
    database_url = str(_value(config, "database_url", ""))
    broker_url = str(_value(config, "celery_broker_url", ""))
    issuer = str(_value(config, "oidc_issuer_url", ""))
    jwks = str(_value(config, "oidc_jwks_url", ""))
    audience = str(_value(config, "oidc_audience", ""))
    metrics_token = _value(config, "metrics_auth_token")
    origins = tuple(_value(config, "allowed_origins", ()) or ())

    return [
        _check("PRODUCTION_MODE", "formal deployment mode", not synthetic, actual="SYNTHETIC_MODE=true" if synthetic else "SYNTHETIC_MODE=false", required="false", detail="正式資料發布不能以合成模式運行。"),
        _check("OIDC_AUTH", "OIDC authentication", auth_mode == "oidc", actual=auth_mode, required="oidc", detail="正式部署禁止 synthetic headers 與 HS256。"),
        _check("SECRET_MANAGER", "secret provider", secret_provider == "aws_secrets_manager", actual=secret_provider, required="aws_secrets_manager", detail="正式 secret 必須由 Secret Manager 提供。"),
        _check("POSTGRES_DATABASE", "PostgreSQL database", database_url.startswith("postgresql"), actual="postgresql" if database_url.startswith("postgresql") else "non-postgresql", required="postgresql", detail="正式 runtime 不得使用 SQLite fallback。"),
        _check("BROKER_CONFIGURED", "background broker", bool(broker_url), actual="configured" if broker_url else "missing", required="configured", detail="大型研究工作必須交由獨立背景程序。"),
        _check("OIDC_ENDPOINTS", "OIDC issuer and JWKS", issuer.startswith("https://") and jwks.startswith("https://") and bool(audience), actual="configured_https" if issuer.startswith("https://") and jwks.startswith("https://") and audience else "missing_or_insecure", required="HTTPS issuer/JWKS + audience", detail="正式 IdP endpoint 必須使用 HTTPS。"),
        _check("METRICS_AUTH", "metrics authentication", bool(metrics_token), actual="configured" if metrics_token else "missing", required="configured", detail="監控端點不得匿名暴露。"),
        _check("ASYNC_EXECUTION", "Celery eager mode", not bool(_value(config, "celery_task_always_eager", False)), actual="eager" if _value(config, "celery_task_always_eager", False) else "distributed", required="distributed", detail="正式環境不得在 API process 內同步執行研究。"),
        _check("ENCRYPTED_BACKUP", "encrypted backup requirement", bool(_value(config, "backup_encryption_required", False)), actual="required" if _value(config, "backup_encryption_required", False) else "not_required", required="required", detail="正式備份需要加密 object storage/KMS。"),
        _check("SECURITY_HEADERS", "security headers", bool(_value(config, "security_headers_enabled", False)), actual="enabled" if _value(config, "security_headers_enabled", False) else "disabled", required="enabled", detail="部署必須啟用基本瀏覽器安全標頭。"),
        _check("CORS_ALLOWLIST", "explicit CORS allow-list", bool(origins) and "*" not in origins, actual="explicit" if origins and "*" not in origins else "wildcard_or_empty", required="explicit non-wildcard", detail="不得以 wildcard CORS 部署。"),
    ]


def evaluate_release_gate(
    job: Any,
    *,
    reviews: Sequence[Any],
    history: Mapping[str, Any],
    config: Any,
) -> dict[str, Any]:
    """Evaluate one immutable research draft without mutating release state."""

    job_id = _value(job, "id")
    result = _value(job, "result_json") or {}
    verification = result.get("verification") or {}
    latest_review = _value(reviews[-1], "decision") if reviews else None
    artifact_root = result.get("artifact_root")
    formal_origin = result.get("origin") not in {None, "", "SYNTHETIC_ONLY"} and result.get("origin") in {
        "FORMAL_DATASET",
        "FORMAL_OBSERVATIONS",
        "OBSERVED_PRODUCTION",
    }

    checks = [
        _check("DATA_ORIGIN", "research data origin", formal_origin, actual=result.get("origin"), required="FORMAL_DATASET", detail="目前 SYNTHETIC_ONLY 結果不可發布；正式資料必須使用明確的 formal origin。"),
        _check("JOB_SUCCEEDED", "verified research job", _value(job, "status") == "SUCCEEDED" and bool(result), actual=_value(job, "status"), required="SUCCEEDED + result_json", detail="研究工作必須完成且具有持久化結果。"),
        _check("PI_REVIEW", "latest PI decision", latest_review == "APPROVE", actual=latest_review or "missing", required="APPROVE", detail="PI APPROVE 只代表審查完成，不會單獨解鎖發布。"),
        _check("CURRENT_REVISION", "current revision", history.get("current_job_id") in {None, job_id}, actual=history.get("current_job_id"), required=job_id, detail="只能評估版本鏈中的最新版本。"),
        _check("OUTPUT_VERIFICATION", "output verification", verification.get("database_integrity") in {True, "ok"} and int(verification.get("checked_output_files") or 0) > 0, actual={"database_integrity": verification.get("database_integrity"), "checked_output_files": verification.get("checked_output_files")}, required={"database_integrity": "ok", "checked_output_files": ">0"}, detail="必須有 verify_outputs.py 的完整性與輸出檔案證據。"),
        _check("SOURCE_PROVENANCE", "source provenance", bool(artifact_root) and bool(result.get("engine_entrypoint")), actual="present" if artifact_root and result.get("engine_entrypoint") else "incomplete", required="artifact_root + engine_entrypoint", detail="原始輸出位置與研究引擎入口必須可追溯。"),
        _check("SCIENTIFIC_RELEASE_LOCK", "scientific release flag", result.get("scientific_release") is False, actual=result.get("scientific_release"), required=False, detail="在 P7 未完成正式資料切換前，科研發布旗標必須保持 false。"),
        _check("PREDICTION_RELEASE_LOCK", "prediction release flag", result.get("prediction_release") is False, actual=result.get("prediction_release"), required=False, detail="在正式模型驗證前，預測發布旗標必須保持 false。"),
    ]
    checks.extend(_production_security_checks(config))
    blocking_codes = [item["code"] for item in checks if item["status"] != "PASS"]
    prerequisites_pass = not blocking_codes
    return {
        "job_id": job_id,
        "status": "READY_FOR_MANUAL_RELEASE" if prerequisites_pass else "BLOCKED",
        "ready_for_manual_release": prerequisites_pass,
        "can_publish": False,
        "release_state": "LOCKED",
        "blocking_codes": blocking_codes,
        "checks": checks,
        "next_actions": [
            "提供正式資料集並以 FORMAL_DATASET origin 重新執行研究工作。" if "DATA_ORIGIN" in blocking_codes else "保留資料來源證據。",
            "完成正式 IdP、Secret Manager、PostgreSQL、Celery、加密備份與監控驗收。" if any(code in blocking_codes for code in {"OIDC_AUTH", "SECRET_MANAGER", "POSTGRES_DATABASE", "BROKER_CONFIGURED", "ENCRYPTED_BACKUP", "METRICS_AUTH"}) else "保留部署安全證據。",
            "P7 不提供自動發布；正式發布仍須依治理流程由授權人員執行。",
        ],
        "evaluated_at": _utc_now(),
    }


def evaluate_deployment_preflight(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Check deployment configuration and recorded runtime evidence.

    Environment values are reduced to safe categories; secret values are never
    returned.  The evidence flags intentionally require an explicit runtime
    acceptance record before a deployment can be considered ready.
    """

    values = dict(env or {})
    flag = lambda name, default=False: values.get(name, "true" if default else "false").lower() in {"1", "true", "yes"}
    origins = tuple(item.strip() for item in values.get("P1_ALLOWED_ORIGINS", "").split(",") if item.strip())

    checks = [
        _check("SYNTHETIC_MODE_OFF", "formal data mode", not flag("SYNTHETIC_MODE", True), actual="synthetic" if flag("SYNTHETIC_MODE", True) else "formal", required="formal", detail="正式資料切換前必須明確關閉 synthetic mode。"),
        _check("AUTH_MODE", "OIDC authentication", values.get("AUTH_MODE", "") == "oidc", actual=values.get("AUTH_MODE", "missing"), required="oidc", detail="禁止 synthetic headers/HS256。"),
        _check("SECRET_PROVIDER", "AWS Secret Manager", values.get("SECRET_PROVIDER", "") == "aws_secrets_manager", actual=values.get("SECRET_PROVIDER", "missing"), required="aws_secrets_manager", detail="正式 secret 不得由 env 或 local file 提供。"),
        _check("SECRET_ID", "secret identifier", bool(values.get("SECRET_MANAGER_SECRET_ID")), actual="configured" if values.get("SECRET_MANAGER_SECRET_ID") else "missing", required="configured", detail="只驗證名稱存在，不輸出 secret 內容。"),
        _check("DATABASE_URL", "PostgreSQL", values.get("DATABASE_URL", "").startswith("postgresql"), actual="postgresql" if values.get("DATABASE_URL", "").startswith("postgresql") else "non-postgresql", required="postgresql", detail="正式資料庫不得使用 SQLite。"),
        _check("BROKER_URL", "RabbitMQ/Celery broker", values.get("CELERY_BROKER_URL", "").startswith(("amqp://", "amqps://")), actual="configured" if values.get("CELERY_BROKER_URL", "").startswith(("amqp://", "amqps://")) else "missing_or_invalid", required="amqp(s)", detail="研究工作必須使用分散式 broker。"),
        _check("OIDC_ENDPOINTS", "OIDC HTTPS endpoints", values.get("OIDC_ISSUER_URL", "").startswith("https://") and values.get("OIDC_JWKS_URL", "").startswith("https://") and bool(values.get("OIDC_AUDIENCE")), actual="configured_https" if values.get("OIDC_ISSUER_URL", "").startswith("https://") and values.get("OIDC_JWKS_URL", "").startswith("https://") and values.get("OIDC_AUDIENCE") else "missing_or_insecure", required="HTTPS issuer/JWKS + audience", detail="正式 IdP 必須透過 HTTPS。"),
        _check("METRICS_TOKEN", "metrics authentication", bool(values.get("METRICS_AUTH_TOKEN")), actual="configured" if values.get("METRICS_AUTH_TOKEN") else "missing", required="configured", detail="監控端點必須受保護。"),
        _check("ASYNC_MODE", "distributed execution", not flag("CELERY_TASK_ALWAYS_EAGER"), actual="distributed" if not flag("CELERY_TASK_ALWAYS_EAGER") else "eager", required="distributed", detail="禁止 API process 內同步執行大型研究工作。"),
        _check("BACKUP_ENCRYPTION", "encrypted backups", flag("P4_BACKUP_ENCRYPTION_REQUIRED"), actual="required" if flag("P4_BACKUP_ENCRYPTION_REQUIRED") else "not_required", required="required", detail="正式備份必須加密。"),
        _check("SECURITY_HEADERS", "security headers and HSTS", flag("P4_SECURITY_HEADERS_ENABLED") and flag("P4_HSTS_ENABLED"), actual="enabled" if flag("P4_SECURITY_HEADERS_ENABLED") and flag("P4_HSTS_ENABLED") else "incomplete", required="both enabled", detail="部署前必須啟用安全標頭與 HSTS。"),
        _check("CORS", "non-wildcard CORS", bool(origins) and "*" not in origins, actual="explicit" if origins and "*" not in origins else "wildcard_or_empty", required="explicit non-wildcard", detail="不得以 wildcard CORS 暴露正式前端。"),
        _check("RLS_RUNTIME", "PostgreSQL RLS runtime evidence", flag("P7_RLS_RUNTIME_VERIFIED"), actual="verified" if flag("P7_RLS_RUNTIME_VERIFIED") else "not_verified", required="verified", detail="需有非 superuser runtime role 與跨 project 負向驗收證據。"),
        _check("BACKUP_RESTORE_RUNTIME", "backup/restore evidence", flag("P7_BACKUP_RESTORE_VERIFIED"), actual="verified" if flag("P7_BACKUP_RESTORE_VERIFIED") else "not_verified", required="verified", detail="需有加密備份與隔離資料庫還原證據。"),
        _check("MONITORING_ALERTS", "monitoring and alert evidence", flag("P7_MONITORING_ALERTS_VERIFIED"), actual="verified" if flag("P7_MONITORING_ALERTS_VERIFIED") else "not_verified", required="verified", detail="需有 metrics scrape、失敗工作與 broker/worker 告警驗收證據。"),
        _check("FORMAL_CUTOVER_APPROVAL", "formal data cutover approval", flag("P7_FORMAL_DATA_CUTOVER_APPROVED"), actual="approved" if flag("P7_FORMAL_DATA_CUTOVER_APPROVED") else "not_approved", required="approved", detail="資料切換必須有部署變更紀錄或授權核准。"),
    ]
    blocking_codes = [item["code"] for item in checks if item["status"] != "PASS"]
    return {
        "status": "READY" if not blocking_codes else "BLOCKED",
        "ready_for_deployment": not blocking_codes,
        "blocking_codes": blocking_codes,
        "checks": checks,
        "evaluated_at": _utc_now(),
        "release_mutation": "disabled_in_p7",
    }
