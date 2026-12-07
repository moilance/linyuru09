from __future__ import annotations

import hashlib
import json
import csv
from io import StringIO
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import plotly.graph_objects as go
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .auth import Principal, check_project, get_principal, require, require_role
from .config import settings
from .contracts import AnalysisJobRequest, FreezeRequest, IoTEvent, QCReviewRequest, RevisionRequest, ReviewDecisionRequest, SnapshotSelectionRequest, SubmitImportRequest
from .db import AnalysisJob, Artifact, AuditEvent, Cycle, Device, Farm, ImportBatch, JobDeadLetter, JobOutbox, Notification, Observation, Pond, Project, ReviewDecision, SchedulerLease, Snapshot, as_dict, compute_audit_event_hash, create_notification, get_session, init_schema, json_hash, new_id, now_iso, record_audit_event, set_session_context
from .demo_data import get_demo_species, species_catalog, species_csv
from .exports import build_csv, build_pdf
from .importer import build_import_status, inspect_artifact, normalize_iot_event, persist_records, preflight_frame, standardize_frame
from .snapshot_integrity import _verify_snapshot_manifest
from ..p3_dispatch import dispatch_pending_once, enqueue_job
from ..p3_celery import broker_connected, celery_available
from ..p35_reconciliation import dead_letter_counts, reconcile_failed_jobs
from ..p4_observability import CONTENT_TYPE_LATEST, METRICS_AVAILABLE, generate_latest, new_request_id, observe_request, refresh_job_health_metrics
from ..p7_release_gate import evaluate_release_gate


app = FastAPI(
    title="智慧水產養殖科研與風險預測平台 P1 API",
    version="0.1.0-p1",
    description="PostgreSQL-first research intake, provenance, QC, snapshot freeze, IoT contract and Plotly series API.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.middleware("http")
async def p4_security_and_observability(request: Request, call_next):
    started = __import__("time").perf_counter()
    request_id = request.headers.get("X-Request-ID") or new_request_id()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    if settings.security_headers_enabled:
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if settings.hsts_enabled:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    observe_request(request, response, started, request_id)
    return response


@app.on_event("startup")
def startup() -> None:
    init_schema()


def db_session(principal: Principal = Depends(get_principal)):
    session = get_session()
    try:
        set_session_context(session, principal.project_id)
        yield session
    finally:
        session.close()


def _scope(principal: Principal, project_id: str, farm_id: Optional[str] = None) -> None:
    check_project(principal, project_id)
    if principal.farm_id and farm_id and principal.farm_id != farm_id:
        raise HTTPException(status_code=404, detail="資源不存在或不在目前 farm scope。")


def _allowed_file(filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in {".csv", ".xlsx"}:
        raise HTTPException(status_code=415, detail="只接受 UTF-8/BOM CSV 或無巨集 XLSX；不執行巨集或公式。")
    return suffix


def _import_response(batch: ImportBatch, artifact: Artifact) -> dict[str, Any]:
    return {
        "import": as_dict(batch),
        "artifact": {**as_dict(artifact), "storage_path": "controlled-object-storage"},
        "source_provenance": {
            "source_id": f"file:{artifact.sha256}", "sha256": artifact.sha256,
            "received_at": artifact.received_at, "received_by": artifact.received_by,
            "mapping_version": batch.mapping_version, "original_retained_read_only": True,
        },
    }


@app.get("/api/v1/health")
def health(session: Session = Depends(db_session)) -> dict[str, Any]:
    project = session.get(Project, "SYNTHETIC-PROJECT") if settings.synthetic_mode else None
    return {
        "status": "ok", "stage": "P3_INFRASTRUCTURE", "database_url_scheme": settings.database_url.split(":", 1)[0],
        "database_mode": "postgresql" if settings.database_url.startswith("postgres") else "sqlite-test-fallback",
        "synthetic_mode": settings.synthetic_mode, "seed_project": project.id if project else None,
        "worker": {
            "celery_connected": broker_connected(),
            "celery_dependency_available": celery_available(),
            "broker_configured": bool(settings.celery_broker_url),
            "outbox_enabled": True,
            "request_handlers_execute_research": False,
        },
        "p4": {
            "auth_mode": settings.auth_mode,
            "secret_provider": settings.secret_provider,
            "oidc_configured": bool(settings.oidc_issuer_url and settings.oidc_jwks_url and settings.oidc_audience),
            "metrics_available": METRICS_AVAILABLE,
            "scientific_release_locked": True,
        },
    }


@app.get("/metrics", include_in_schema=False)
def metrics(x_metrics_token: Optional[str] = Header(default=None)) -> Response:
    if not settings.synthetic_mode and x_metrics_token != settings.metrics_auth_token:
        raise HTTPException(status_code=401, detail="metrics token required")
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/v1/operations/status")
def operations_status(principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    require(principal, "read")
    project_id = principal.project_id
    job_statuses = {status: int(session.scalar(select(func.count()).select_from(AnalysisJob).where(AnalysisJob.project_id == project_id, AnalysisJob.status == status)) or 0) for status in ("QUEUED", "RUNNING", "SUCCEEDED", "FAILED")}
    outbox_statuses = {status: int(session.scalar(select(func.count()).select_from(JobOutbox).join(AnalysisJob, JobOutbox.job_id == AnalysisJob.id).where(AnalysisJob.project_id == project_id, JobOutbox.status == status)) or 0) for status in ("PENDING", "DISPATCHING", "DISPATCHED", "FAILED_STALE")}
    stale_cutoff = (datetime.now(timezone.utc) - timedelta(seconds=settings.watchdog_timeout_seconds)).isoformat()
    stale_running = int(session.scalar(select(func.count()).select_from(AnalysisJob).where(AnalysisJob.project_id == project_id, AnalysisJob.status == "RUNNING", AnalysisJob.heartbeat_at.is_not(None), AnalysisJob.heartbeat_at < stale_cutoff)) or 0)
    lease = session.scalar(select(SchedulerLease).where(SchedulerLease.name == "analysis-scheduler"))
    platform = health(session)
    refresh_job_health_metrics(session)
    return {
        "status": "ok",
        "generated_at": now_iso(),
        "scope": project_id,
        "health": platform,
        "jobs": {"by_status": job_statuses, "stale_running": stale_running},
        "outbox": {"by_status": outbox_statuses, "pending": outbox_statuses["PENDING"]},
        "dead_letters": {"by_status": dead_letter_counts(session, project_id), "release_locked": True},
        "scheduler": {"lease": as_dict(lease) if lease else None, "watchdog_timeout_seconds": settings.watchdog_timeout_seconds},
        "release": {
            "origin": "SYNTHETIC_ONLY",
            "scientific_release": False,
            "prediction_release": False,
            "locked": True,
            "metric": "aqua_scientific_release_lock",
        },
    }


@app.get("/api/v1/operations/dead-letters")
def operations_dead_letters(
    limit: int = Query(100, ge=1, le=200),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    require(principal, "read")
    rows = list(
        session.scalars(
            select(JobDeadLetter)
            .where(JobDeadLetter.project_id == principal.project_id)
            .order_by(JobDeadLetter.created_at.desc())
            .limit(limit)
        )
    )
    return {
        "scope": principal.project_id,
        "dead_letters": [as_dict(row) for row in rows],
        "counts": dead_letter_counts(session, principal.project_id),
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }


@app.post("/api/v1/operations/reconcile")
def operations_reconcile(
    limit: int = Query(100, ge=1, le=500),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    require_role(principal, "system_admin")
    return reconcile_failed_jobs(session, project_id=principal.project_id, limit=limit, actor_id=principal.user_id)


@app.get("/api/v1/me")
def me(principal: Principal = Depends(get_principal)) -> dict[str, Any]:
    return {"user_id": principal.user_id, "role": principal.role, "project_id": principal.project_id, "farm_id": principal.farm_id}


@app.get("/api/v1/reference/contract")
def contract(principal: Principal = Depends(get_principal)) -> dict[str, Any]:
    return {
        "schema_version": "0.1-proposed",
        "transport": {"manual": ["CSV", "XLSX"], "iot": ["HTTPS JSON", "MQTT gateway seam"]},
        "measurement": ["channel_id", "variable_code", "value", "unit"],
        "event": ["device_id", "event_id", "sequence_no", "observed_at", "measurements", "firmware_version"],
        "server_fields": ["project_id", "farm_id", "pond_id", "cycle_id", "received_at", "available_at", "qc_status", "source_id", "calibration_version"],
        "unit_policy": {"salinity": "g/kg", "do": "mg/L", "temperature": "degC", "ph": "pH"},
        "missing_value_policy": "保留缺值並標記 REVIEW/REJECT；不補零。",
        "scientific_state": "P1 intake only; no released research model or management advice.",
        "principal": {"user_id": principal.user_id, "role": principal.role, "project_id": principal.project_id},
    }


@app.get("/api/v1/demo/species")
def demo_species_catalog(principal: Principal = Depends(get_principal)) -> dict[str, Any]:
    """Return API-backed synthetic species datasets for product validation."""
    require(principal, "read")
    return species_catalog(principal.project_id)


@app.get("/api/v1/demo/species/{species_id}/csv")
def demo_species_csv(species_id: str, principal: Principal = Depends(get_principal)) -> Response:
    """Download a deterministic synthetic CSV for the normal intake workflow."""
    require(principal, "read")
    if get_demo_species(species_id) is None:
        raise HTTPException(status_code=404, detail="找不到合成物種資料集。")
    return Response(
        content=species_csv(species_id),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{species_id}-synthetic-demo.csv"'},
    )


@app.get("/api/v1/dashboard")
def dashboard(principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    require(principal, "read")
    import_query = select(ImportBatch).where(ImportBatch.project_id == principal.project_id).order_by(ImportBatch.created_at.desc()).limit(20)
    observation_query = select(func.count(Observation.id)).where(Observation.project_id == principal.project_id)
    qualified_query = select(func.count(Observation.id)).where(Observation.project_id == principal.project_id, Observation.qc_status == "PASS")
    if principal.farm_id:
        import_query = import_query.where(ImportBatch.farm_id == principal.farm_id)
        observation_query = observation_query.where(Observation.farm_id == principal.farm_id)
        qualified_query = qualified_query.where(Observation.farm_id == principal.farm_id)
    imports = list(session.scalars(import_query))
    import_rows = []
    for item in imports:
        row = as_dict(item)
        artifact = session.get(Artifact, item.artifact_id)
        row["filename"] = artifact.filename if artifact else None
        import_rows.append(row)
    observations = session.scalar(observation_query) or 0
    qualified = session.scalar(qualified_query) or 0
    return {
        "project_id": principal.project_id,
        "imports": import_rows,
        "counts": {"observations_total": int(observations), "observations_qc_pass": int(qualified)},
        "kpi_state": "ENGINEERING_INTAKE_ONLY",
        "scientific_notice": "沒有合格快照與研究執行結果時，不顯示風險機率、效能或管理 KPI。",
    }


@app.get("/api/v1/research-readiness")
def research_readiness(principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    """Evaluate whether the current project has a defensible QC-ready dataset."""
    require(principal, "read")
    query = select(ImportBatch).where(ImportBatch.project_id == principal.project_id).order_by(ImportBatch.created_at.asc())
    if principal.farm_id:
        query = query.where(ImportBatch.farm_id == principal.farm_id)
    batches = list(session.scalars(query))
    counts = {status: sum(1 for batch in batches if batch.status == status) for status in ("PREFLIGHTED", "QC_REVIEW", "QC_PASS", "QC_REJECT")}
    eligible_ids = [batch.id for batch in batches if batch.status == "QC_PASS"]
    blocked_reasons: list[dict[str, Any]] = []
    if not batches:
        blocked_reasons.append({"code": "NO_IMPORTS", "label": "尚無資料收件批次", "detail": "先完成 CSV/XLSX 或 IoT 資料收件。"})
    if counts["PREFLIGHTED"]:
        blocked_reasons.append({"code": "PREFLIGHTED_PENDING", "label": "仍有待確認提交的批次", "detail": f"{counts['PREFLIGHTED']} 批資料尚未完成使用者提交。"})
    if counts["QC_REVIEW"]:
        blocked_reasons.append({"code": "QC_REVIEW_PENDING", "label": "仍有待人工 QC 的批次", "detail": f"{counts['QC_REVIEW']} 批資料需要 QC review 決策。"})
    if not eligible_ids:
        blocked_reasons.append({"code": "NO_QC_PASS", "label": "沒有 QC_PASS 批次", "detail": "沒有任何批次可供建立 FROZEN snapshot。"})
    ready = bool(eligible_ids) and not counts["PREFLIGHTED"] and not counts["QC_REVIEW"]
    return {
        "ready_for_snapshot": ready,
        "scope": principal.project_id,
        "counts": counts,
        "eligible_import_ids": eligible_ids,
        "blocked_reasons": blocked_reasons,
        "source": "database import status and QC review state",
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }


@app.post("/api/v1/imports/preflight")
async def preflight_import(
    file: UploadFile = File(...),
    purpose: str = Form("monitoring"),
    project_id: str = Form("SYNTHETIC-PROJECT"),
    farm_id: Optional[str] = Form(None),
    pond_id: Optional[str] = Form(None),
    cycle_id: Optional[str] = Form(None),
    study_id: Optional[str] = Form(None),
    mapping_version: str = Form("p1-contract-v1"),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    require(principal, "import")
    _scope(principal, project_id, farm_id)
    if farm_id:
        farm = session.get(Farm, farm_id)
        if farm is None or farm.project_id != project_id:
            raise HTTPException(status_code=404, detail="farm 不存在或不屬於 project。")
    if pond_id:
        pond = session.get(Pond, pond_id)
        if pond is None or pond.farm_id != farm_id:
            raise HTTPException(status_code=404, detail="pond 不存在或不屬於 farm。")
    if cycle_id:
        cycle = session.get(Cycle, cycle_id)
        if cycle is None or cycle.pond_id != pond_id:
            raise HTTPException(status_code=404, detail="cycle 不存在或不屬於 pond。")
    suffix = _allowed_file(file.filename or "")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="檔案為空。")
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail=f"單檔上限為 {settings.max_upload_bytes // 1024 // 1024} MB。")
    try:
        inspection = inspect_artifact(content, suffix)
        if inspection.archive_path_issue:
            raise ValueError("XLSX 內含不安全的絕對路徑或 .. 路徑。")
        if inspection.macro_present:
            raise ValueError("拒收含 VBA 巨集的檔案；平台不執行巨集。")
        if inspection.formula_cells:
            raise ValueError("拒收含公式的 XLSX；未驗證的快取值不可作分析資料。")
        summary = preflight_frame(inspection.frame)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"P1 preflight 失敗：{exc}") from exc
    from .storage import save_artifact
    artifact_id, path, digest = save_artifact(content, file.filename or "upload.csv")
    artifact = Artifact(
        id=artifact_id, project_id=project_id, source_type="manual_file", filename=Path(file.filename or "upload.csv").name,
        file_type=suffix.lstrip("."), sha256=digest, size_bytes=len(content), storage_path=str(path),
        received_at=now_iso(), received_by=principal.user_id,
        metadata_json={"formula_cells": inspection.formula_cells, "macro_present": inspection.macro_present, "preflight": summary},
    )
    session.add(artifact)
    previous_artifact = session.scalar(select(Artifact).where(Artifact.project_id == project_id, Artifact.sha256 == digest, Artifact.id != artifact_id))
    previous_import = None
    if previous_artifact:
        previous_import = session.scalar(select(ImportBatch).where(ImportBatch.artifact_id == previous_artifact.id).order_by(ImportBatch.created_at).limit(1))
    batch = ImportBatch(
        id=new_id("imp"), project_id=project_id, farm_id=farm_id, pond_id=pond_id, cycle_id=cycle_id, study_id=study_id,
        artifact_id=artifact_id, purpose=purpose, mapping_version=mapping_version, status="PREFLIGHTED", created_by=principal.user_id,
        created_at=now_iso(), duplicate_of=previous_import.id if previous_import else None, preview_json={"head": inspection.frame.head(10).fillna("").to_dict(orient="records"), "summary": summary}, qc_summary_json={},
    )
    session.add(batch)
    record_audit_event(
        session, project_id=project_id, actor_id=principal.user_id, actor_role=principal.role,
        action="IMPORT_PREFLIGHTED", resource_type="import_batch", resource_id=batch.id,
        metadata={"filename": artifact.filename, "sha256": artifact.sha256, "mapping_version": mapping_version},
    )
    session.commit()
    response = _import_response(batch, artifact)
    response["preflight"] = {"status": "READY", "duplicate_of": batch.duplicate_of, "formula_cells": inspection.formula_cells, "macro_present": inspection.macro_present}
    return response


@app.get("/api/v1/imports")
def list_imports(principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> list[dict[str, Any]]:
    require(principal, "read")
    query = select(ImportBatch).where(ImportBatch.project_id == principal.project_id).order_by(ImportBatch.created_at.desc()).limit(100)
    if principal.farm_id:
        query = query.where(ImportBatch.farm_id == principal.farm_id)
    return [as_dict(item) for item in session.scalars(query)]


@app.get("/api/v1/imports/{import_id}")
def import_detail(import_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    require(principal, "read")
    batch = session.get(ImportBatch, import_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="找不到匯入批次。")
    _scope(principal, batch.project_id, batch.farm_id)
    artifact = session.get(Artifact, batch.artifact_id)
    if artifact is None:
        raise HTTPException(status_code=500, detail="原始來源索引遺失。")
    return _import_response(batch, artifact)


@app.get("/api/v1/imports/{import_id}/qc-history")
def qc_history(import_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    """Return the redacted, project-scoped intake/QC history for one batch."""
    require(principal, "read")
    batch = session.get(ImportBatch, import_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="找不到匯入批次。")
    _scope(principal, batch.project_id, batch.farm_id)
    events = list(session.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.project_id == batch.project_id,
            AuditEvent.resource_type == "import_batch",
            AuditEvent.resource_id == batch.id,
            AuditEvent.action.in_(["IMPORT_PREFLIGHTED", "IMPORT_SUBMITTED", "QC_REVIEW_DECIDED"]),
        )
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
    ))
    return {
        "import_id": batch.id,
        "current_status": batch.status,
        "events": [as_dict(event) for event in events],
        "scope": principal.project_id,
        "source": "project-scoped redacted QC history",
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }


@app.post("/api/v1/imports/{import_id}/submit")
def submit_import(import_id: str, request: SubmitImportRequest, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    require(principal, "import")
    batch = session.get(ImportBatch, import_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="找不到匯入批次。")
    _scope(principal, batch.project_id, batch.farm_id)
    artifact = session.get(Artifact, batch.artifact_id)
    if artifact is None:
        raise HTTPException(status_code=500, detail="原始來源索引遺失。")
    if batch.status in {"QC_PASS", "QC_REVIEW", "QC_REJECT"}:
        return {"import": as_dict(batch), "idempotent": True, "message": "此匯入已提交；不重複寫入。"}
    if not request.acknowledge_preview:
        raise HTTPException(status_code=409, detail="請確認 preflight 預覽後再提交。")
    path = Path(artifact.storage_path)
    try:
        inspection = inspect_artifact(path.read_bytes(), f".{artifact.file_type}")
        records = standardize_frame(
            inspection.frame, content_sha256=artifact.sha256, project_id=batch.project_id,
            farm_id=batch.farm_id, pond_id=batch.pond_id, cycle_id=batch.cycle_id, study_id=batch.study_id,
            source_type="manual_file", mapping_version=batch.mapping_version, received_at=artifact.received_at,
        )
    except Exception as exc:
        batch.status = "QC_REJECT"
        batch.qc_summary_json = {"fatal": str(exc)}
        session.commit()
        raise HTTPException(status_code=422, detail=f"標準化失敗：{exc}") from exc
    for record in records:
        record["artifact_id"] = artifact.id
        record["import_id"] = batch.id
    counts = persist_records(session, records, import_id=batch.id)
    batch.status = build_import_status(counts)
    batch.submitted_by = principal.user_id
    batch.submitted_at = now_iso()
    batch.qc_summary_json = counts
    record_audit_event(
        session, project_id=batch.project_id, actor_id=principal.user_id, actor_role=principal.role,
        action="IMPORT_SUBMITTED", resource_type="import_batch", resource_id=batch.id,
        metadata={"status": batch.status, "counts": counts},
    )
    session.commit()
    return {"import": as_dict(batch), "counts": counts, "source_provenance": {"source_id": f"file:{artifact.sha256}", "sha256": artifact.sha256, "original_retained_read_only": True}}


@app.post("/api/v1/imports/{import_id}/qc-review")
def review_import_qc(import_id: str, request: QCReviewRequest, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    """Apply one project-scoped QC decision to a batch awaiting human review."""
    require(principal, "qc")
    batch = session.get(ImportBatch, import_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="找不到匯入批次。")
    _scope(principal, batch.project_id, batch.farm_id)
    if batch.status != "QC_REVIEW":
        raise HTTPException(status_code=409, detail="只有 QC_REVIEW 批次可以提交 QC 決策。")
    summary = dict(batch.qc_summary_json or {})
    if summary.get("review"):
        raise HTTPException(status_code=409, detail="此批次已經有 QC 決策，不可重複提交。")
    previous_status = batch.status
    next_status = "QC_PASS" if request.decision == "PASS" else "QC_REJECT"
    review = {
        "decision": request.decision,
        "reason": request.reason.strip(),
        "reviewer_id": principal.user_id,
        "reviewer_role": principal.role,
        "reviewed_at": now_iso(),
    }
    summary["review"] = review
    batch.qc_summary_json = summary
    batch.status = next_status
    record_audit_event(
        session,
        project_id=batch.project_id,
        actor_id=principal.user_id,
        actor_role=principal.role,
        action="QC_REVIEW_DECIDED",
        resource_type="import_batch",
        resource_id=batch.id,
        reason=request.reason.strip(),
        metadata={"decision": request.decision, "previous_status": previous_status, "new_status": next_status},
    )
    session.commit()
    return {
        "import": as_dict(batch),
        "decision": review,
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }


@app.post("/api/v1/iot/events")
def ingest_iot(
    event: IoTEvent,
    x_device_token: Optional[str] = Header(default=None),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> JSONResponse:
    require(principal, "import")
    if not x_device_token:
        raise HTTPException(status_code=401, detail="缺少可撤銷的 device token。")
    device = session.get(Device, event.device_id)
    if device is None or device.status != "ACTIVE":
        raise HTTPException(status_code=403, detail="未知或已撤銷的裝置。")
    if hashlib.sha256(x_device_token.encode()).hexdigest() != device.token_hash:
        raise HTTPException(status_code=403, detail="device token 無效。")
    _scope(principal, device.project_id, device.farm_id)
    records = normalize_iot_event(
        event, project_id=device.project_id, farm_id=device.farm_id, pond_id=device.pond_id, cycle_id=device.cycle_id,
        calibration_version=device.calibration_version, source_id=f"iot:{event.device_id}:{event.event_id}",
    )
    counts = persist_records(session, records)
    record_audit_event(
        session, project_id=device.project_id, actor_id=principal.user_id, actor_role=principal.role,
        action="IOT_EVENT_ACCEPTED", resource_type="device_event", resource_id=event.event_id,
        metadata={"device_id": event.device_id, "sequence_no": event.sequence_no, "counts": counts},
    )
    session.commit()
    status = "ACCEPTED" if counts["conflict"] == 0 else "ACCEPTED_WITH_CONFLICT_QC"
    return JSONResponse(status_code=202, content={"status": status, "ack_after_persist": True, "event_id": event.event_id, "counts": counts, "server_scope": {"project_id": device.project_id, "farm_id": device.farm_id, "pond_id": device.pond_id, "cycle_id": device.cycle_id}, "scientific_state": "INGESTED_NOT_RESEARCH_RELEASED"})


@app.get("/api/v1/observations/series")
def observation_series(
    variable_code: str = Query(...),
    farm_id: Optional[str] = Query(default=None),
    pond_id: Optional[str] = Query(default=None),
    include_review: bool = Query(default=False),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    require(principal, "read")
    if principal.farm_id and farm_id is None:
        farm_id = principal.farm_id
    _scope(principal, principal.project_id, farm_id)
    statuses = ["PASS", "REVIEW"] if include_review else ["PASS"]
    query = select(Observation).where(Observation.project_id == principal.project_id, Observation.variable_code == variable_code, Observation.qc_status.in_(statuses)).order_by(Observation.observed_at_utc)
    if farm_id:
        query = query.where(Observation.farm_id == farm_id)
    if pond_id:
        query = query.where(Observation.pond_id == pond_id)
    rows = list(session.scalars(query.limit(2000)))
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=[row.observed_at_utc for row in rows], y=[row.value for row in rows], mode="lines+markers",
        connectgaps=False, name=variable_code, customdata=[[row.qc_status, row.unit, row.source_id] for row in rows],
        hovertemplate="%{x}<br>%{y} %{customdata[1]}<br>QC=%{customdata[0]}<br>%{customdata[2]}<extra></extra>",
    ))
    fig.update_layout(template="plotly_white", title=f"{variable_code}｜合格時間序列", xaxis_title="observed_at (UTC)", yaxis_title=variable_code, margin=dict(l=48, r=24, t=56, b=48))
    return {"figure": fig.to_plotly_json(), "points": len(rows), "variable_code": variable_code, "source": "PostgreSQL observation query", "no_data_is_not_zero": True}


@app.get("/api/v1/observations/quality-summary")
def observation_quality_summary(
    farm_id: Optional[str] = Query(default=None),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    """Return API-derived observation QC, missing-value, source and Plotly summaries."""
    require(principal, "read")
    if principal.farm_id and farm_id is None:
        farm_id = principal.farm_id
    _scope(principal, principal.project_id, farm_id)
    query = select(Observation).where(Observation.project_id == principal.project_id)
    if farm_id:
        query = query.where(Observation.farm_id == farm_id)
    rows = list(session.scalars(query.limit(10000)))
    statuses = ("PASS", "REVIEW", "REJECT")
    status_counts = {status: sum(1 for row in rows if row.qc_status == status) for status in statuses}
    variable_codes = sorted({row.variable_code for row in rows})
    source_counts: dict[str, int] = {}
    missing_values = 0
    variable_summary: list[dict[str, Any]] = []
    for variable in variable_codes:
        variable_rows = [row for row in rows if row.variable_code == variable]
        variable_summary.append({
            "variable_code": variable,
            "observations": len(variable_rows),
            "missing_values": sum(1 for row in variable_rows if row.value is None),
            "qc": {status: sum(1 for row in variable_rows if row.qc_status == status) for status in statuses},
        })
    for row in rows:
        source_counts[row.source_type] = source_counts.get(row.source_type, 0) + 1
        missing_values += int(row.value is None)
    figure = go.Figure()
    for status in statuses:
        figure.add_trace(go.Bar(
            name=status,
            x=variable_codes,
            y=[sum(1 for row in rows if row.variable_code == variable and row.qc_status == status) for variable in variable_codes],
        ))
    figure.update_layout(
        template="plotly_white", barmode="stack", title="觀測資料 QC 分布", xaxis_title="variable_code",
        yaxis_title="observations", margin=dict(l=48, r=24, t=56, b=48), legend_title="QC status",
    )
    return {
        "scope": principal.project_id,
        "farm_id": farm_id,
        "observations_total": len(rows),
        "missing_values": missing_values,
        "qc_status_counts": status_counts,
        "source_type_counts": source_counts,
        "variables": variable_summary,
        "figure": figure.to_plotly_json(),
        "source": "PostgreSQL observation query",
        "no_data_is_not_zero": True,
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }


@app.get("/api/v1/observations/export.csv")
def export_observations_csv(
    farm_id: Optional[str] = Query(default=None),
    variable_code: Optional[str] = Query(default=None, max_length=80),
    qc_status: str = Query(default="PASS", pattern="^(PASS|REVIEW|REJECT)$"),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> Response:
    """Export a scoped, QC-labelled observation extract without raw payloads."""
    require(principal, "read")
    if principal.farm_id and farm_id is None:
        farm_id = principal.farm_id
    _scope(principal, principal.project_id, farm_id)
    query = select(Observation).where(Observation.project_id == principal.project_id, Observation.qc_status == qc_status).order_by(Observation.observed_at_utc)
    if farm_id:
        query = query.where(Observation.farm_id == farm_id)
    if variable_code:
        query = query.where(Observation.variable_code == variable_code)
    rows = list(session.scalars(query.limit(10000)))
    columns = ["observation_id", "project_id", "farm_id", "pond_id", "cycle_id", "variable_code", "value", "unit", "observed_at_utc", "qc_status", "qc_reasons", "source_id", "source_type", "mapping_version", "calibration_version"]
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({
            "observation_id": row.id, "project_id": row.project_id, "farm_id": row.farm_id, "pond_id": row.pond_id,
            "cycle_id": row.cycle_id, "variable_code": row.variable_code, "value": row.value, "unit": row.unit,
            "observed_at_utc": row.observed_at_utc, "qc_status": row.qc_status, "qc_reasons": ";".join(row.qc_reasons or []),
            "source_id": row.source_id, "source_type": row.source_type, "mapping_version": row.mapping_version,
            "calibration_version": row.calibration_version,
        })
    export_id = new_id("export")
    record_audit_event(
        session,
        project_id=principal.project_id,
        actor_id=principal.user_id,
        actor_role=principal.role,
        action="OBSERVATION_EXPORT_REQUESTED",
        resource_type="observation_export",
        resource_id=export_id,
        reason="QC-safe observation extract requested.",
        metadata={"farm_id": farm_id, "variable_code": variable_code, "qc_status": qc_status, "row_count": len(rows), "schema_version": "p27-observation-export-v1"},
    )
    session.commit()
    safe_project = "".join(character for character in principal.project_id if character.isalnum() or character in "-_") or "project"
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="observations-{safe_project}-{qc_status.lower()}.csv"', "X-Export-ID": export_id},
    )


def _snapshot_selection_preview(import_ids: list[str], principal: Principal, session: Session) -> dict[str, Any]:
    if len(set(import_ids)) != len(import_ids):
        raise HTTPException(status_code=422, detail="import_ids 不得重複，避免 manifest 順序與來源計數歧義。")
    batches = [session.get(ImportBatch, item) for item in import_ids]
    if any(item is None for item in batches):
        raise HTTPException(status_code=404, detail="有匯入批次不存在。")
    if any(item.project_id != principal.project_id for item in batches if item):
        raise HTTPException(status_code=404, detail="匯入批次不在目前 project scope。")
    if principal.farm_id and any(item.farm_id != principal.farm_id for item in batches if item):
        raise HTTPException(status_code=404, detail="匯入批次不在目前 farm scope。")
    observations = list(session.scalars(select(Observation).where(Observation.import_id.in_(import_ids), Observation.project_id == principal.project_id).order_by(Observation.id)))
    if principal.farm_id:
        observations = [item for item in observations if item.farm_id == principal.farm_id]

    source_rows: list[dict[str, Any]] = []
    source_hashes: list[str] = []
    missing_artifacts: list[str] = []
    for batch in batches:
        artifact = session.get(Artifact, batch.artifact_id)
        if artifact is None or not artifact.sha256:
            missing_artifacts.append(batch.id)
        else:
            source_hashes.append(artifact.sha256)
        source_rows.append({
            "import_id": batch.id,
            "artifact_id": artifact.id if artifact else None,
            "filename": artifact.filename if artifact else None,
            "sha256": artifact.sha256 if artifact else None,
            "source_type": artifact.source_type if artifact else None,
            "received_at": artifact.received_at if artifact else None,
            "received_by": artifact.received_by if artifact else None,
            "mapping_version": batch.mapping_version,
        })
    status_counts = {status: sum(1 for batch in batches if batch.status == status) for status in ("QC_PASS", "QC_REVIEW", "QC_REJECT", "PREFLIGHTED")}
    checks = [
        {"code": "PROJECT_FARM_SCOPE", "label": "Project／farm scope", "status": "PASS", "actual": principal.project_id, "required": principal.project_id, "detail": "所有選取批次與 normalized observations 都在目前 project／farm scope。"},
        {"code": "QC_PASS_ONLY", "label": "QC_PASS 批次", "status": "PASS" if all(item.status == "QC_PASS" for item in batches) else "BLOCKED", "actual": status_counts, "required": {"QC_PASS": len(batches), "QC_REVIEW": 0, "QC_REJECT": 0, "PREFLIGHTED": 0}, "detail": "只有完成 QC_PASS 且沒有待處理 QC 的批次可以凍結。"},
        {"code": "INDEPENDENT_REVIEW", "label": "獨立核准者", "status": "PASS" if all(item.created_by != principal.user_id for item in batches) else "BLOCKED", "actual": sorted({item.created_by for item in batches}), "required": f"created_by != {principal.user_id}", "detail": "建立資料的使用者不能同時擔任該批次的凍結核准者。"},
        {"code": "OBSERVATION_ROWS", "label": "Normalized observations", "status": "PASS" if observations else "BLOCKED", "actual": len(observations), "required": "> 0", "detail": "manifest 必須列出實際 normalized observation IDs，不接受只有檔案沒有資料列的 snapshot。"},
        {"code": "SOURCE_SHA256", "label": "原始來源雜湊", "status": "PASS" if not missing_artifacts and len(source_hashes) == len(batches) else "BLOCKED", "actual": len(source_hashes), "required": len(batches), "detail": "每個匯入批次都必須能回溯到保留中的原始 artifact 與 SHA-256。"},
    ]
    manifest = {
        "manifest_schema_version": "p29-snapshot-manifest-v1",
        "origin": "SYNTHETIC_ONLY",
        "project_id": principal.project_id,
        "farm_id": principal.farm_id,
        "import_ids": import_ids,
        "observation_ids": [item.id for item in observations],
        "counts": {"imports": len(batches), "observations": len(observations), "qc_pass_observations": sum(1 for item in observations if item.qc_status == "PASS")},
        "qc_status_counts": {status: sum(1 for item in observations if item.qc_status == status) for status in ("PASS", "REVIEW", "REJECT")},
        "source_sha256": source_hashes,
        "sources": source_rows,
    }
    return {
        "selection": {"import_ids": import_ids, "batch_count": len(batches), "scope": principal.project_id},
        "checks": checks,
        "ready_for_freeze": all(check["status"] == "PASS" for check in checks),
        "manifest": manifest,
        "manifest_sha256": json_hash(manifest),
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
        "source": "database import/artifact/observation query",
    }


@app.post("/api/v1/snapshots/selection-preview")
def snapshot_selection_preview(request: SnapshotSelectionRequest, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    require(principal, "read")
    return _snapshot_selection_preview(request.import_ids, principal, session)


@app.post("/api/v1/snapshots/freeze")
def freeze_snapshot(request: FreezeRequest, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    require(principal, "freeze")
    actor_batches = [session.get(ImportBatch, item) for item in request.import_ids]
    if any(item is not None and item.project_id == principal.project_id and item.created_by == principal.user_id for item in actor_batches):
        raise HTTPException(status_code=403, detail="上傳者不能核准／凍結自己建立的匯入批次。")
    preview = _snapshot_selection_preview(request.import_ids, principal, session)
    if not preview["ready_for_freeze"]:
        blocked = [check["code"] for check in preview["checks"] if check["status"] != "PASS"]
        raise HTTPException(status_code=409, detail={"message": "選取資料集尚未通過 snapshot manifest 驗證。", "blocking_codes": blocked, "checks": preview["checks"]})
    batches = [session.get(ImportBatch, item) for item in request.import_ids]
    observations = list(session.scalars(select(Observation).where(Observation.import_id.in_(request.import_ids), Observation.project_id == principal.project_id).order_by(Observation.id)))
    manifest = {
        **preview["manifest"], "schema_version": "snapshot-v1", "selection_manifest_sha256": preview["manifest_sha256"],
        "artifact_sha256": preview["manifest"]["source_sha256"], "created_by": principal.user_id, "created_at": now_iso(), "approval_note": request.approval_note,
    }
    snapshot = Snapshot(id=new_id("snap"), project_id=principal.project_id, name=request.name, created_by=principal.user_id, created_at=now_iso(), manifest_json=manifest, manifest_sha256=json_hash(manifest))
    session.add(snapshot)
    record_audit_event(
        session, project_id=principal.project_id, actor_id=principal.user_id, actor_role=principal.role,
        action="SNAPSHOT_FROZEN", resource_type="snapshot", resource_id=snapshot.id,
        reason=request.approval_note, metadata={"import_ids": request.import_ids, "observation_count": len(observations), "manifest_sha256": snapshot.manifest_sha256},
    )
    session.commit()
    return {"snapshot": as_dict(snapshot), "release_state": "FROZEN_FOR_RESEARCH_REVIEW_ONLY", "model_release": False}


@app.get("/api/v1/snapshots")
def list_snapshots(principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> list[dict[str, Any]]:
    """List project-scoped immutable snapshots for research preparation."""
    require(principal, "read")
    snapshots = session.scalars(
        select(Snapshot)
        .where(Snapshot.project_id == principal.project_id)
        .order_by(Snapshot.created_at.desc())
        .limit(20)
    )
    return [as_dict(snapshot) for snapshot in snapshots]


@app.get("/api/v1/snapshots/{snapshot_id}/manifest-verification")
def verify_snapshot_manifest(snapshot_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    """Recompute an immutable snapshot manifest against persisted sources and observations."""
    require(principal, "read")
    snapshot = session.get(Snapshot, snapshot_id)
    if snapshot is None or snapshot.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到 snapshot 或 scope 不符。")
    return _verify_snapshot_manifest(snapshot, principal, session)


@app.post("/api/v1/analysis-jobs")
def create_analysis_job(request: AnalysisJobRequest, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> JSONResponse:
    require(principal, "jobs")
    snapshot = session.get(Snapshot, request.snapshot_id)
    if snapshot is None or snapshot.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到 snapshot 或 scope 不符。")
    existing = session.scalar(select(AnalysisJob).where(AnalysisJob.idempotency_key == request.idempotency_key))
    if existing:
        return JSONResponse(status_code=200, content={"job": as_dict(existing), "idempotent": True, "worker": "CELERY_NOT_CONNECTED"})
    try:
        verification = _verify_snapshot_manifest(snapshot, principal, session)
    except HTTPException as error:
        # Missing source rows are also an integrity failure.  Preserve the
        # existing HTTP semantics while recording why research creation was
        # blocked before re-raising a compact, machine-readable 409.
        if error.status_code == 404:
            raise
        blocking_codes = ["MANIFEST_SOURCE_REFERENCE"]
        record_audit_event(
            session, project_id=principal.project_id, actor_id=principal.user_id, actor_role=principal.role,
            action="ANALYSIS_JOB_BLOCKED_MANIFEST_INTEGRITY", resource_type="snapshot", resource_id=snapshot.id,
            reason="研究工作建立被 manifest integrity gate 阻擋。",
            metadata={"snapshot_id": snapshot.id, "job_type": request.job_type, "blocking_codes": blocking_codes, "error": str(error.detail)},
        )
        session.commit()
        raise HTTPException(
            status_code=409,
            detail={"message": "snapshot manifest integrity gate 未通過，研究工作未建立。", "blocking_codes": blocking_codes, "verification_status": "BLOCKED"},
        ) from error

    if verification["verification_status"] != "PASS":
        blocking_codes = [check["code"] for check in verification["checks"] if check["status"] != "PASS"]
        record_audit_event(
            session, project_id=principal.project_id, actor_id=principal.user_id, actor_role=principal.role,
            action="ANALYSIS_JOB_BLOCKED_MANIFEST_INTEGRITY", resource_type="snapshot", resource_id=snapshot.id,
            reason="研究工作建立被 manifest integrity gate 阻擋。",
            metadata={
                "snapshot_id": snapshot.id, "job_type": request.job_type, "blocking_codes": blocking_codes,
                "manifest_sha256": verification["manifest_sha256"], "recomputed_manifest_sha256": verification["recomputed_manifest_sha256"],
            },
        )
        session.commit()
        raise HTTPException(
            status_code=409,
            detail={
                "message": "snapshot manifest integrity gate 未通過，研究工作未建立。",
                "blocking_codes": blocking_codes,
                "verification_status": verification["verification_status"],
                "manifest_sha256": verification["manifest_sha256"],
                "recomputed_manifest_sha256": verification["recomputed_manifest_sha256"],
            },
        )

    record_audit_event(
        session, project_id=principal.project_id, actor_id=principal.user_id, actor_role=principal.role,
        action="SNAPSHOT_MANIFEST_VERIFIED_FOR_ANALYSIS", resource_type="snapshot", resource_id=snapshot.id,
        reason="研究工作建立前通過 snapshot manifest integrity gate。",
        metadata={
            "snapshot_id": snapshot.id, "job_type": request.job_type,
            "manifest_sha256": verification["manifest_sha256"], "verification_status": verification["verification_status"],
        },
    )
    job = AnalysisJob(
        id=new_id("job"), project_id=principal.project_id, snapshot_id=snapshot.id, job_type=request.job_type,
        status="QUEUED", idempotency_key=request.idempotency_key, parameters_json=request.parameters,
        created_by=principal.user_id, created_at=now_iso(),
    )
    session.add(job)
    session.flush()
    create_notification(
        session,
        project_id=job.project_id,
        job_id=job.id,
        kind="JOB_ACCEPTED",
        title="研究工作已受理",
        message="工作已寫入佇列，等待背景程序處理。",
        payload={"job_status": "QUEUED", "research_state": "PENDING_BACKGROUND_WORK", "release_state": "LOCKED"},
    )
    enqueue_job(session, job)
    record_audit_event(
        session, project_id=job.project_id, actor_id=principal.user_id, actor_role=principal.role,
        action="ANALYSIS_JOB_CREATED", resource_type="analysis_job", resource_id=job.id,
        metadata={"snapshot_id": job.snapshot_id, "job_type": job.job_type, "revision_no": job.revision_no},
    )
    session.commit()
    dispatch = dispatch_pending_once(session, limit=1)
    worker_state = "CELERY_CONNECTED" if dispatch["dispatched"] else "CELERY_NOT_CONNECTED"
    return JSONResponse(status_code=202, content={"job": as_dict(job), "worker": worker_state, "outbox": dispatch, "message": "已入列；HTTP request 不執行研究運算。"})


@app.post("/api/v1/analysis-jobs/{job_id}/revisions")
def create_analysis_revision(
    job_id: str,
    request: RevisionRequest,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> JSONResponse:
    """Create a new immutable job version after a PI RETURN decision."""
    require(principal, "jobs")
    parent = session.get(AnalysisJob, job_id)
    if parent is None or parent.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到研究工作或 scope 不符。")
    existing_by_key = session.scalar(select(AnalysisJob).where(AnalysisJob.idempotency_key == request.idempotency_key))
    if existing_by_key:
        return JSONResponse(status_code=200, content={"job": as_dict(existing_by_key), "idempotent": True, "worker": "CELERY_NOT_CONNECTED"})
    if parent.status != "SUCCEEDED" or not parent.result_json:
        raise HTTPException(status_code=409, detail="只有已驗證完成的研究工作可以建立修訂版本。")
    if parent.result_json.get("origin") != "SYNTHETIC_ONLY" or parent.result_json.get("scientific_release") is not False or parent.result_json.get("prediction_release") is not False:
        raise HTTPException(status_code=409, detail="研究輸出未符合合成資料 release lock。")
    returned = session.scalar(
        select(ReviewDecision)
        .where(ReviewDecision.job_id == parent.id, ReviewDecision.decision == "RETURN")
        .order_by(ReviewDecision.created_at.desc())
        .limit(1)
    )
    if returned is None:
        raise HTTPException(status_code=409, detail="只有 PI 已退回的研究草稿可以建立新版本。")
    child = session.scalar(
        select(AnalysisJob)
        .where(AnalysisJob.revision_of_job_id == parent.id)
        .order_by(AnalysisJob.created_at.desc())
        .limit(1)
    )
    if child is not None:
        raise HTTPException(status_code=409, detail="此退回版本已有修訂工作；請沿著最新版本繼續。")
    snapshot_id = request.snapshot_id or parent.snapshot_id
    snapshot = session.get(Snapshot, snapshot_id)
    if snapshot is None or snapshot.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到修訂版本使用的 snapshot 或 scope 不符。")
    if snapshot.status != "FROZEN":
        raise HTTPException(status_code=409, detail="修訂版本只能使用 FROZEN snapshot。")
    parameters = dict(parent.parameters_json or {})
    parameters.update(request.parameters)
    parameters["revision_note"] = request.reason
    job = AnalysisJob(
        id=new_id("job"), project_id=principal.project_id, snapshot_id=snapshot.id,
        job_type=request.job_type or parent.job_type, status="QUEUED",
        idempotency_key=request.idempotency_key, parameters_json=parameters,
        revision_of_job_id=parent.id, revision_no=parent.revision_no + 1,
        revision_note=request.reason, created_by=principal.user_id, created_at=now_iso(),
    )
    session.add(job)
    session.flush()
    create_notification(
        session,
        project_id=job.project_id,
        job_id=job.id,
        kind="JOB_ACCEPTED",
        title="研究修訂版本已受理",
        message="新版本已關聯至 PI 退回的研究草稿，等待背景程序處理。",
        payload={
            "job_status": "QUEUED", "research_state": "REVISION_PENDING_BACKGROUND_WORK",
            "release_state": "LOCKED", "revision_of_job_id": parent.id, "revision_no": job.revision_no,
        },
    )
    enqueue_job(session, job)
    record_audit_event(
        session, project_id=job.project_id, actor_id=principal.user_id, actor_role=principal.role,
        action="ANALYSIS_REVISION_CREATED", resource_type="analysis_job", resource_id=job.id,
        reason=request.reason, metadata={"revision_of_job_id": parent.id, "revision_no": job.revision_no},
    )
    session.commit()
    dispatch = dispatch_pending_once(session, limit=1)
    worker_state = "CELERY_CONNECTED" if dispatch["dispatched"] else "CELERY_NOT_CONNECTED"
    return JSONResponse(status_code=202, content={"job": as_dict(job), "worker": worker_state, "outbox": dispatch, "message": "修訂版本已入列；原版本與 PI 退回紀錄均保留。"})


@app.get("/api/v1/analysis-jobs")
def list_analysis_jobs(principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> list[dict[str, Any]]:
    require(principal, "read")
    jobs = session.scalars(select(AnalysisJob).where(AnalysisJob.project_id == principal.project_id).order_by(AnalysisJob.created_at.desc()).limit(20))
    summaries = []
    for job in jobs:
        item = as_dict(job)
        item.pop("result_json", None)
        item.pop("error_message", None)
        summaries.append(item)
    return summaries


@app.get("/api/v1/notifications")
def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    """Return database-backed, project-scoped workflow notifications."""
    require(principal, "read")
    query = select(Notification).where(Notification.project_id == principal.project_id)
    if unread_only:
        query = query.where(Notification.status == "UNREAD")
    notifications = list(session.scalars(query.order_by(Notification.created_at.desc()).limit(limit)))
    unread_count = session.scalar(
        select(func.count(Notification.id)).where(
            Notification.project_id == principal.project_id,
            Notification.status == "UNREAD",
        )
    ) or 0
    return {
        "notifications": [as_dict(item) for item in notifications],
        "unread_count": int(unread_count),
        "scope": principal.project_id,
        "source": "database notification center",
    }


@app.post("/api/v1/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    require(principal, "read")
    notification = session.get(Notification, notification_id)
    if notification is None or notification.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到通知或不在目前 project scope。")
    if notification.status != "READ":
        notification.status = "READ"
        notification.read_at = now_iso()
        record_audit_event(
            session, project_id=notification.project_id, actor_id=principal.user_id, actor_role=principal.role,
            action="NOTIFICATION_READ", resource_type="notification", resource_id=notification.id,
        )
        session.commit()
    return {"notification": as_dict(notification), "idempotent": notification.status == "READ"}


@app.get("/api/v1/audit-events")
def list_audit_events(
    action: Optional[str] = Query(default=None, max_length=80),
    resource_type: Optional[str] = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    """Read the project-scoped append-only audit trail; no mutation endpoint exists."""
    require(principal, "admin")
    query = select(AuditEvent).where(AuditEvent.project_id == principal.project_id)
    if action:
        query = query.where(AuditEvent.action == action)
    if resource_type:
        query = query.where(AuditEvent.resource_type == resource_type)
    events = list(session.scalars(query.order_by(AuditEvent.created_at.desc()).limit(limit)))
    return {
        "events": [as_dict(event) for event in events],
        "scope": principal.project_id,
        "source": "append-only project audit trail",
        "filters": {"action": action, "resource_type": resource_type, "limit": limit},
    }


@app.get("/api/v1/audit-events/integrity")
def audit_events_integrity(
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    """Recompute event hashes and fail closed if an audit row was altered."""
    require(principal, "admin")
    events = list(
        session.scalars(
            select(AuditEvent)
            .where(AuditEvent.project_id == principal.project_id)
            .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        )
    )
    invalid_event_ids = [
        event.id for event in events
        if compute_audit_event_hash(
            event_id=event.id, project_id=event.project_id, actor_id=event.actor_id,
            actor_role=event.actor_role, action=event.action, resource_type=event.resource_type,
            resource_id=event.resource_id, reason=event.reason,
            metadata=event.metadata_json, created_at=event.created_at,
        ) != event.event_hash
    ]
    return {
        "status": "PASS" if not invalid_event_ids else "BLOCKED",
        "checked_events": len(events),
        "invalid_event_ids": invalid_event_ids,
        "scope": principal.project_id,
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }


def _revision_history(job: AnalysisJob, session: Session) -> dict[str, Any]:
    jobs = list(
        session.scalars(
            select(AnalysisJob)
            .where(AnalysisJob.project_id == job.project_id)
            .order_by(AnalysisJob.created_at.asc())
        )
    )
    by_id = {item.id: item for item in jobs}
    by_parent: dict[str, list[AnalysisJob]] = {}
    for item in jobs:
        if item.revision_of_job_id:
            by_parent.setdefault(item.revision_of_job_id, []).append(item)
    root = job
    seen: set[str] = set()
    while root.revision_of_job_id and root.revision_of_job_id in by_id and root.id not in seen:
        seen.add(root.id)
        root = by_id[root.revision_of_job_id]
    chain: list[AnalysisJob] = []
    current = root
    seen.clear()
    while current.id not in seen:
        chain.append(current)
        seen.add(current.id)
        children = by_parent.get(current.id, [])
        if not children:
            break
        current = children[-1]
    revisions: list[dict[str, Any]] = []
    for item in chain:
        summary = as_dict(item)
        summary.pop("result_json", None)
        summary.pop("error_message", None)
        decisions = list(
            session.scalars(
                select(ReviewDecision)
                .where(ReviewDecision.job_id == item.id)
                .order_by(ReviewDecision.created_at.asc())
            )
        )
        summary["reviews"] = [as_dict(decision) for decision in decisions]
        summary["is_current"] = item.id == job.id
        revisions.append(summary)
    return {
        "root_job_id": root.id,
        "current_job_id": chain[-1].id if chain else job.id,
        "revisions": revisions,
        "release_state": "LOCKED",
    }


@app.get("/api/v1/analysis-jobs/{job_id}/history")
def get_analysis_history(job_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    require(principal, "read")
    job = session.get(AnalysisJob, job_id)
    if job is None or job.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到研究工作。")
    return _revision_history(job, session)


@app.get("/api/v1/analysis-jobs/{job_id}/release-gate")
def get_release_gate(job_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    """Return a read-only P7 release decision for the project-scoped job."""
    require(principal, "read")
    job = session.get(AnalysisJob, job_id)
    if job is None or job.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到研究工作或不在目前 project scope。")
    history = _revision_history(job, session)
    reviews = list(
        session.scalars(
            select(ReviewDecision)
            .where(ReviewDecision.job_id == job.id)
            .order_by(ReviewDecision.created_at.asc())
        )
    )
    return evaluate_release_gate(job, reviews=reviews, history=history, config=settings)


@app.get("/api/v1/analysis-jobs/{job_id}")
def get_analysis_job(job_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    require(principal, "read")
    job = session.get(AnalysisJob, job_id)
    if job is None or job.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到工作。")
    return {"job": as_dict(job), "worker": "CELERY_NOT_CONNECTED" if job.status == "QUEUED" else "P2_LOCAL_WORKER", "research_result_available": job.status == "SUCCEEDED", "scientific_release": False}


@app.get("/api/v1/analysis-jobs/{job_id}/lifecycle")
def get_analysis_job_lifecycle(job_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    """Return a project-scoped, read-only lifecycle view for one research job."""
    require(principal, "read")
    job = session.get(AnalysisJob, job_id)
    if job is None or job.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到研究工作或不在目前 project scope。")
    state_by_action = {
        "ANALYSIS_JOB_DISPATCHED": "QUEUED",
        "ANALYSIS_JOB_DISPATCH_FAILED": "QUEUED",
        "ANALYSIS_JOB_RUNNING": "RUNNING",
        "ANALYSIS_JOB_SUCCEEDED": "SUCCEEDED",
        "ANALYSIS_JOB_FAILED": "FAILED",
        "ANALYSIS_JOB_WATCHDOG_FAILED": "FAILED",
    }
    events = list(
        session.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.project_id == principal.project_id,
                AuditEvent.resource_type == "analysis_job",
                AuditEvent.resource_id == job.id,
            )
            .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        )
    )
    timeline = []
    for event in events:
        item = as_dict(event)
        item["state"] = state_by_action.get(event.action, job.status)
        timeline.append(item)
    return {
        "job_id": job.id,
        "current_status": job.status,
        "scope": principal.project_id,
        "source": "job-scoped append-only audit trail",
        "events": timeline,
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }


@app.get("/api/v1/analysis-jobs/{job_id}/download-history")
def get_analysis_job_download_history(job_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    """Return the redacted, project-scoped audit trail for research dossier downloads."""
    require(principal, "read")
    job = session.get(AnalysisJob, job_id)
    if job is None or job.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到研究工作或不在目前 project scope。")
    events = list(
        session.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.project_id == principal.project_id,
                AuditEvent.resource_type == "analysis_job",
                AuditEvent.resource_id == job.id,
                AuditEvent.action == "RESEARCH_DRAFT_EXPORTED",
            )
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        )
    )
    return {
        "job_id": job.id,
        "events": [
            {
                "id": event.id,
                "format": str((event.metadata_json or {}).get("format", "unknown")).upper(),
                "actor_id": event.actor_id,
                "actor_role": event.actor_role,
                "created_at": event.created_at,
                "event_hash": event.event_hash,
                "metadata": {
                    key: value
                    for key, value in (event.metadata_json or {}).items()
                    if key in {"format", "schema_version", "review_id"}
                },
            }
            for event in events
        ],
        "scope": principal.project_id,
        "source": "analysis job export audit trail",
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }


@app.get("/api/v1/analysis-jobs/{job_id}/research")
def get_research_result(job_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> Any:
    """Return only verified P2 output already persisted by the independent worker."""
    require(principal, "read")
    job = session.get(AnalysisJob, job_id)
    if job is None or job.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到研究工作。")
    if job.status != "SUCCEEDED" or not job.result_json:
        return JSONResponse(status_code=202, content={
            "job_id": job.id, "status": job.status, "research_result_available": False,
            "scientific_release": False, "message": "研究工作尚未產生可驗證輸出。",
        })
    result = job.result_json
    if result.get("origin") != "SYNTHETIC_ONLY" or result.get("scientific_release") is not False or result.get("prediction_release") is not False:
        raise HTTPException(status_code=409, detail="研究輸出未符合合成資料 release lock。")
    metrics = result.get("metrics", [])
    labels = [f"{row.get('cohort')} · {row.get('partition')} · {row.get('tier')}" for row in metrics if row.get("brier") is not None]
    brier_values = [row.get("brier") for row in metrics if row.get("brier") is not None]
    customdata = [[row.get("n"), row.get("events"), row.get("auc"), row.get("origin")] for row in metrics if row.get("brier") is not None]
    figure = go.Figure()
    if labels:
        figure.add_trace(go.Bar(
            x=labels, y=brier_values, customdata=customdata,
            hovertemplate="%{x}<br>Brier=%{y:.4f}<br>n=%{customdata[0]} · events=%{customdata[1]}<br>AUC=%{customdata[2]:.4f}<extra></extra>",
            name="Brier score",
        ))
    figure.update_layout(
        template="plotly_white", title="合成驗證模型比較｜Brier score",
        xaxis_title="cohort · partition · tier", yaxis_title="Brier score（越低越好）",
        margin=dict(l=48, r=24, t=56, b=110), showlegend=False,
    )
    review = session.scalar(
        select(ReviewDecision)
        .where(ReviewDecision.job_id == job.id)
        .order_by(ReviewDecision.created_at.desc())
        .limit(1)
    )
    return {
        "job_id": job.id, "status": job.status, "origin": result.get("origin"),
        "scientific_release": result.get("scientific_release"), "prediction_release": result.get("prediction_release"),
        "engine_entrypoint": result.get("engine_entrypoint"), "artifact_root": result.get("artifact_root"),
        "report": result.get("report", {}), "model_cards": result.get("model_cards", []),
        "metrics": metrics, "verification": result.get("verification", {}),
        "figure": figure.to_plotly_json(), "source": "verified research output / metrics.csv",
        "review": as_dict(review) if review else None,
    }


@app.get("/api/v1/research-runs/compare")
def compare_research_runs(
    job_ids: Optional[str] = Query(default=None, max_length=2000),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    """Compare persisted, verified research runs without calculating in the browser."""
    require(principal, "read")
    requested_ids = list(dict.fromkeys(item.strip() for item in (job_ids or "").split(",") if item.strip()))
    query = select(AnalysisJob).where(AnalysisJob.project_id == principal.project_id, AnalysisJob.status == "SUCCEEDED")
    if requested_ids:
        query = query.where(AnalysisJob.id.in_(requested_ids))
    else:
        query = query.limit(8)
    jobs = list(session.scalars(query.order_by(AnalysisJob.created_at.desc())))
    if requested_ids and {job.id for job in jobs} != set(requested_ids):
        raise HTTPException(status_code=404, detail="有研究工作不存在或不在目前 project scope。")

    categories = sorted({
        f"{row.get('cohort')} · {row.get('partition')} · {row.get('tier')}"
        for job in jobs
        for row in (job.result_json or {}).get("metrics", [])
        if row.get("brier") is not None
    })
    figure = go.Figure()
    runs: list[dict[str, Any]] = []
    metric_rows: list[dict[str, Any]] = []
    for job in jobs:
        result = job.result_json or {}
        if result.get("origin") != "SYNTHETIC_ONLY" or result.get("scientific_release") is not False or result.get("prediction_release") is not False:
            raise HTTPException(status_code=409, detail="研究工作未符合 SYNTHETIC_ONLY release lock。")
        metrics = result.get("metrics", [])
        values_by_category = {
            f"{row.get('cohort')} · {row.get('partition')} · {row.get('tier')}": row.get("brier")
            for row in metrics
            if row.get("brier") is not None
        }
        values = [values_by_category.get(category) for category in categories]
        figure.add_trace(go.Bar(
            name=job.id,
            x=categories,
            y=values,
            customdata=[[job.snapshot_id, job.id] for _ in categories],
            hovertemplate="%{x}<br>Brier=%{y:.4f}<br>job=%{customdata[1]}<br>snapshot=%{customdata[0]}<extra></extra>",
        ))
        verification = result.get("verification", {})
        runs.append({
            "job_id": job.id,
            "job_type": job.job_type,
            "snapshot_id": job.snapshot_id,
            "created_at": job.created_at,
            "origin": result.get("origin"),
            "verification_status": "VERIFIED" if verification.get("database_integrity") in {True, "ok"} else "CHECK",
            "metrics_count": len(metrics),
            "model_card_count": len(result.get("model_cards", [])),
            "release_state": "LOCKED",
        })
        metric_rows.extend({"job_id": job.id, **row} for row in metrics)
    figure.update_layout(
        template="plotly_white", title="合成驗證工作比較｜Brier score",
        xaxis_title="cohort · partition · tier", yaxis_title="Brier score（越低越好）",
        barmode="group", margin=dict(l=48, r=24, t=56, b=110),
    )
    return {
        "runs": runs,
        "metrics": metric_rows,
        "figure": figure.to_plotly_json(),
        "scope": principal.project_id,
        "source": "verified research output / metrics.csv",
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }


@app.get("/api/v1/analysis-jobs/{job_id}/provenance")
def get_analysis_provenance(job_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    """Return a redacted, project-scoped reproducibility dossier for one job."""
    require(principal, "read")
    job = session.get(AnalysisJob, job_id)
    if job is None or job.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到研究工作或不在目前 project scope。")
    result = job.result_json or {}
    if result and (result.get("origin") != "SYNTHETIC_ONLY" or result.get("scientific_release") is not False or result.get("prediction_release") is not False):
        raise HTTPException(status_code=409, detail="研究輸出未符合 SYNTHETIC_ONLY release lock。")
    snapshot = session.get(Snapshot, job.snapshot_id)
    if snapshot is None or snapshot.project_id != principal.project_id:
        raise HTTPException(status_code=409, detail="研究工作缺少 project-scoped snapshot。")
    manifest = snapshot.manifest_json or {}
    import_ids = list(manifest.get("import_ids", []))
    imports = list(session.scalars(select(ImportBatch).where(ImportBatch.project_id == principal.project_id, ImportBatch.id.in_(import_ids)))) if import_ids else []
    artifacts = {artifact.id: artifact for artifact in session.scalars(select(Artifact).where(Artifact.project_id == principal.project_id, Artifact.id.in_([item.artifact_id for item in imports])))} if imports else {}
    source_rows = [
        {
            "import_id": item.id,
            "status": item.status,
            "mapping_version": item.mapping_version,
            "artifact_id": item.artifact_id,
            "filename": artifacts[item.artifact_id].filename if item.artifact_id in artifacts else None,
            "sha256": artifacts[item.artifact_id].sha256 if item.artifact_id in artifacts else None,
            "received_at": artifacts[item.artifact_id].received_at if item.artifact_id in artifacts else None,
        }
        for item in imports
    ]
    lifecycle_events = list(
        session.scalars(
            select(AuditEvent)
            .where(AuditEvent.project_id == principal.project_id, AuditEvent.resource_type == "analysis_job", AuditEvent.resource_id == job.id)
            .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        )
    )
    reviews = list(session.scalars(select(ReviewDecision).where(ReviewDecision.project_id == principal.project_id, ReviewDecision.job_id == job.id).order_by(ReviewDecision.created_at.asc())))
    verification = result.get("verification", {})
    return {
        "job": {"id": job.id, "status": job.status, "job_type": job.job_type, "created_by": job.created_by, "created_at": job.created_at, "snapshot_id": job.snapshot_id},
        "snapshot": {
            "id": snapshot.id, "name": snapshot.name, "status": snapshot.status, "created_by": snapshot.created_by,
            "created_at": snapshot.created_at, "manifest_sha256": snapshot.manifest_sha256,
            "import_ids": import_ids, "observation_count": (manifest.get("counts") or {}).get("observations", len(manifest.get("observation_ids", []))),
        },
        "sources": source_rows,
        "output": {
            "origin": result.get("origin", "SYNTHETIC_ONLY"), "artifact_root": result.get("artifact_root"),
            "engine_entrypoint": result.get("engine_entrypoint"), "metrics_count": len(result.get("metrics", [])),
            "model_card_count": len(result.get("model_cards", [])), "verification_status": "VERIFIED" if verification.get("database_integrity") in {True, "ok"} else "CHECK",
            "verification": verification,
        },
        "lifecycle": {
            "event_count": len(lifecycle_events),
            "events": [{"id": event.id, "action": event.action, "actor_role": event.actor_role, "created_at": event.created_at, "event_hash": event.event_hash} for event in lifecycle_events],
        },
        "reviews": [{"id": item.id, "decision": item.decision, "reviewer_role": item.reviewer_role, "created_at": item.created_at, "result_hash": item.result_hash} for item in reviews],
        "scope": principal.project_id,
        "source": "snapshot manifest + source artifact index + verified research output",
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }


def _reviewable_job(job_id: str, principal: Principal, session: Session) -> tuple[AnalysisJob, dict[str, Any], Optional[ReviewDecision]]:
    require(principal, "read")
    job = session.get(AnalysisJob, job_id)
    if job is None or job.project_id != principal.project_id:
        raise HTTPException(status_code=404, detail="找不到研究工作。")
    if job.status != "SUCCEEDED" or not job.result_json:
        raise HTTPException(status_code=409, detail="研究工作尚未產生可審查或匯出的驗證輸出。")
    result = job.result_json
    if result.get("origin") != "SYNTHETIC_ONLY" or result.get("scientific_release") is not False or result.get("prediction_release") is not False:
        raise HTTPException(status_code=409, detail="研究輸出未符合合成資料 release lock。")
    review = session.scalar(
        select(ReviewDecision)
        .where(ReviewDecision.job_id == job.id)
        .order_by(ReviewDecision.created_at.desc())
        .limit(1)
    )
    return job, result, review


@app.get("/api/v1/analysis-jobs/{job_id}/review")
def get_review_decision(job_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> dict[str, Any]:
    job, _result, current = _reviewable_job(job_id, principal, session)
    decisions = list(
        session.scalars(
            select(ReviewDecision)
            .where(ReviewDecision.job_id == job.id)
            .order_by(ReviewDecision.created_at.asc())
        )
    )
    return {
        "job_id": job.id,
        "current": as_dict(current) if current else None,
        "decisions": [as_dict(item) for item in decisions],
        "reviewable": current is None,
        "release_state": "LOCKED",
    }


@app.post("/api/v1/analysis-jobs/{job_id}/review")
def create_review_decision(
    job_id: str,
    request: ReviewDecisionRequest,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(db_session),
) -> dict[str, Any]:
    require_role(principal, "pi")
    job, result, current = _reviewable_job(job_id, principal, session)
    if job.created_by == principal.user_id:
        raise HTTPException(status_code=403, detail="PI 不得審查自己建立的研究工作。")
    if current is not None:
        raise HTTPException(status_code=409, detail="PI 審查決策為不可覆寫紀錄；請建立新的研究工作版本。")
    decision = ReviewDecision(
        id=new_id("review"), project_id=job.project_id, job_id=job.id,
        decision=request.decision, reason=request.reason,
        reviewer_id=principal.user_id, reviewer_role=principal.role,
        created_at=now_iso(), result_hash=json_hash(result),
    )
    session.add(decision)
    record_audit_event(
        session, project_id=job.project_id, actor_id=principal.user_id, actor_role=principal.role,
        action="PI_REVIEW_DECIDED", resource_type="review_decision", resource_id=decision.id,
        reason=request.reason, metadata={"job_id": job.id, "decision": request.decision, "result_hash": decision.result_hash},
    )
    kind = "PI_REVIEW_APPROVED" if request.decision == "APPROVE" else "PI_REVIEW_RETURNED"
    create_notification(
        session,
        project_id=job.project_id,
        job_id=job.id,
        kind=kind,
        title="PI 審查已完成" if request.decision == "APPROVE" else "研究草稿已退回",
        message=("草稿已通過 PI 審查，但仍未進入發布。" if request.decision == "APPROVE" else "草稿已退回；請建立新的研究工作版本後再審查。"),
        payload={
            "job_status": job.status,
            "research_state": "PI_APPROVED" if request.decision == "APPROVE" else "RETURNED",
            "release_state": "LOCKED",
        },
    )
    session.commit()
    return {
        "decision": as_dict(decision),
        "release_state": "LOCKED",
        "message": "審查決策已寫入不可覆寫紀錄；科研結果仍不可發布。",
    }


@app.get("/api/v1/analysis-jobs/{job_id}/exports.csv")
def export_research_csv(job_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> Response:
    job, result, review = _reviewable_job(job_id, principal, session)
    content = build_csv(job, result, as_dict(review) if review else None)
    record_audit_event(
        session, project_id=job.project_id, actor_id=principal.user_id, actor_role=principal.role,
        action="RESEARCH_DRAFT_EXPORTED", resource_type="analysis_job", resource_id=job.id,
        metadata={"format": "csv", "review_id": review.id if review else None},
    )
    session.commit()
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="research-draft-{job.id}.csv"'},
    )


@app.get("/api/v1/analysis-jobs/{job_id}/exports.pdf")
def export_research_pdf(job_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> Response:
    job, result, review = _reviewable_job(job_id, principal, session)
    content = build_pdf(job, {**result, "source": "verified research output / metrics.csv"}, as_dict(review) if review else None)
    record_audit_event(
        session, project_id=job.project_id, actor_id=principal.user_id, actor_role=principal.role,
        action="RESEARCH_DRAFT_EXPORTED", resource_type="analysis_job", resource_id=job.id,
        metadata={"format": "pdf", "review_id": review.id if review else None},
    )
    session.commit()
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="research-draft-{job.id}.pdf"'},
    )


@app.get("/api/v1/analysis-jobs/{job_id}/exports.json")
def export_research_json(job_id: str, principal: Principal = Depends(get_principal), session: Session = Depends(db_session)) -> Response:
    """Export a redacted machine-readable reproducibility dossier for a verified draft."""
    job, result, review = _reviewable_job(job_id, principal, session)
    provenance = get_analysis_provenance(job_id, principal, session)
    dossier = {
        "schema_version": "p22-research-dossier-v1",
        "job": provenance["job"],
        "snapshot": provenance["snapshot"],
        "sources": provenance["sources"],
        "research_output": {
            "origin": result.get("origin"),
            "scientific_release": result.get("scientific_release"),
            "prediction_release": result.get("prediction_release"),
            "artifact_root": result.get("artifact_root"),
            "engine_entrypoint": result.get("engine_entrypoint"),
            "report": result.get("report", {}),
            "model_cards": result.get("model_cards", []),
            "metrics": result.get("metrics", []),
            "verification": result.get("verification", {}),
        },
        "lifecycle": provenance["lifecycle"],
        "review": as_dict(review) if review else None,
        "scope": principal.project_id,
        "source": "verified research output + provenance dossier",
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }
    record_audit_event(
        session, project_id=job.project_id, actor_id=principal.user_id, actor_role=principal.role,
        action="RESEARCH_DRAFT_EXPORTED", resource_type="analysis_job", resource_id=job.id,
        metadata={"format": "json", "schema_version": dossier["schema_version"], "review_id": review.id if review else None},
    )
    session.commit()
    content = json.dumps(dossier, ensure_ascii=False, indent=2, sort_keys=True)
    return Response(
        content=content,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="research-dossier-{job.id}.json"'},
    )


# Keep direct TestClient use deterministic as well as ASGI startup use.
init_schema()

