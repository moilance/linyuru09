"""Independent P2 worker for the preserved synthetic research engine."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any, Optional

import pandas as pd
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .p1.config import settings
from .p1.auth import Principal
from .p1.db import AnalysisJob, SessionLocal, Snapshot, as_dict, create_notification, get_session, init_schema, now_iso, record_audit_event, set_session_context
from .p1.research_adapter import run_allowlisted
from .p1.snapshot_integrity import _verify_snapshot_manifest
from .p3_retry import WorkerRetryableError
from .p3_runtime import finish_attempt, start_attempt


def _claim(session: Session, job_id: Optional[str] = None, worker_id: str = "p2-local-worker") -> Optional[AnalysisJob]:
    # Select a candidate, then claim it with a conditional UPDATE.  The
    # UPDATE row count is the ownership decision; two workers may observe the
    # same QUEUED row, but only one can transition it to RUNNING.
    for _ in range(8):
        query = select(AnalysisJob).where(AnalysisJob.status == "QUEUED").order_by(AnalysisJob.created_at).limit(1)
        if job_id:
            query = select(AnalysisJob).where(AnalysisJob.id == job_id, AnalysisJob.status == "QUEUED")
        candidate = session.scalar(query)
        if candidate is None:
            return None
        claimed_at = now_iso()
        claimed = session.execute(
            update(AnalysisJob)
            .where(AnalysisJob.id == candidate.id, AnalysisJob.status == "QUEUED")
            .values(status="RUNNING", claimed_at=claimed_at, heartbeat_at=claimed_at)
        )
        if claimed.rowcount != 1:
            session.rollback()
            if job_id:
                return None
            continue
        session.commit()
        job = session.get(AnalysisJob, candidate.id)
        if job is None:
            return None
        break
    else:
        return None
    attempt = start_attempt(session, job, worker_id)
    record_audit_event(
        session, project_id=job.project_id, actor_id=worker_id, actor_role="worker",
        action="ANALYSIS_JOB_RUNNING", resource_type="analysis_job", resource_id=job.id,
        metadata={"attempt_id": attempt.id, "attempt_no": attempt.attempt_no, "claim_mode": "conditional_update"},
    )
    session.commit()
    return job


def _fail(session: Session, job: AnalysisJob, message: str, *, output_root: Optional[Path] = None) -> dict[str, Any]:
    job.status = "FAILED"
    job.error_message = message[:4000]
    job.result_json = {"origin": "SYNTHETIC_ONLY", "scientific_release": False, "prediction_release": False, "error": message, "artifact_root": str(output_root) if output_root else None}
    job.heartbeat_at = now_iso()
    finish_attempt(session, job.id, "FAILED", message)
    record_audit_event(
        session, project_id=job.project_id, actor_id="worker", actor_role="worker",
        action="ANALYSIS_JOB_FAILED", resource_type="analysis_job", resource_id=job.id,
        reason=message, metadata={"artifact_root": str(output_root) if output_root else None},
    )
    create_notification(
        session,
        project_id=job.project_id,
        job_id=job.id,
        kind="JOB_FAILED",
        title="研究工作驗證失敗",
        message="背景工作未產生可檢查草稿；請查看工作錯誤與驗證紀錄。",
        payload={"job_status": "FAILED", "research_state": "VERIFICATION_FAILED", "release_state": "LOCKED"},
    )
    session.commit()
    return {"job": as_dict(job)}


def _revalidate_manifest_before_execution(session: Session, job: AnalysisJob, worker_id: str) -> Optional[dict[str, Any]]:
    """Fail closed if the frozen input changed after API admission.

    The API gate protects job creation; this second check protects the interval
    between queueing and worker execution.  No research subprocess may start
    until this check returns a persisted PASS.
    """
    snapshot = session.get(Snapshot, job.snapshot_id)
    principal = Principal(user_id=worker_id, role="system_admin", project_id=job.project_id)
    try:
        if snapshot is None:
            raise RuntimeError("研究工作引用的 snapshot 不存在。")
        verification = _verify_snapshot_manifest(snapshot, principal, session)
    except Exception as exc:
        blocking_codes = ["MANIFEST_REVALIDATION_ERROR"]
        message = f"Worker manifest revalidation blocked：{exc}"
        record_audit_event(
            session, project_id=job.project_id, actor_id=worker_id, actor_role="worker",
            action="ANALYSIS_JOB_BLOCKED_WORKER_MANIFEST_INTEGRITY", resource_type="snapshot", resource_id=job.snapshot_id,
            reason=message, metadata={"job_id": job.id, "blocking_codes": blocking_codes, "verification_status": "BLOCKED"},
        )
        _fail(session, job, message)
        return None
    if verification["verification_status"] != "PASS":
        blocking_codes = [check["code"] for check in verification["checks"] if check["status"] != "PASS"]
        message = f"Worker manifest revalidation blocked：{','.join(blocking_codes)}"
        record_audit_event(
            session, project_id=job.project_id, actor_id=worker_id, actor_role="worker",
            action="ANALYSIS_JOB_BLOCKED_WORKER_MANIFEST_INTEGRITY", resource_type="snapshot", resource_id=job.snapshot_id,
            reason=message,
            metadata={
                "job_id": job.id, "blocking_codes": blocking_codes,
                "manifest_sha256": verification["manifest_sha256"],
                "recomputed_manifest_sha256": verification["recomputed_manifest_sha256"],
            },
        )
        _fail(session, job, message)
        return None
    record_audit_event(
        session, project_id=job.project_id, actor_id=worker_id, actor_role="worker",
        action="SNAPSHOT_MANIFEST_REVALIDATED_BEFORE_EXECUTION", resource_type="snapshot", resource_id=job.snapshot_id,
        metadata={"job_id": job.id, "manifest_sha256": verification["manifest_sha256"], "verification_status": "PASS"},
    )
    session.commit()
    return verification


def _schedule_retry(session: Session, job: AnalysisJob, message: str, worker_id: str) -> None:
    """Return a transiently failed job to QUEUED for Celery task retry."""
    job.status = "QUEUED"
    job.error_message = message[:4000]
    job.heartbeat_at = now_iso()
    finish_attempt(session, job.id, "RETRY", message)
    record_audit_event(
        session, project_id=job.project_id, actor_id=worker_id, actor_role="worker",
        action="ANALYSIS_JOB_RETRY_SCHEDULED", resource_type="analysis_job", resource_id=job.id,
        reason=message, metadata={"retryable": True, "status_after_retry_schedule": "QUEUED"},
    )
    session.commit()


def run_job_once(session: Session, *, job_id: Optional[str] = None, output_root: Optional[Path] = None, worker_id: str = "p2-local-worker") -> dict[str, Any]:
    if not settings.synthetic_mode:
        raise RuntimeError("P2 synthetic worker 只允許在 SYNTHETIC_MODE=true 執行。")
    job = _claim(session, job_id, worker_id)
    if job is None:
        if job_id:
            duplicate = session.get(AnalysisJob, job_id)
            if duplicate is not None and duplicate.status != "QUEUED":
                record_audit_event(
                    session, project_id=duplicate.project_id, actor_id=worker_id, actor_role="worker",
                    action="ANALYSIS_JOB_DUPLICATE_DELIVERY_IGNORED", resource_type="analysis_job", resource_id=duplicate.id,
                    reason="重複的 Celery delivery 未重新執行已被 claim 或已完成的工作。",
                    metadata={"status": duplicate.status, "idempotent": True},
                )
                session.commit()
                return {"job": as_dict(duplicate), "status": "DUPLICATE_DELIVERY_IGNORED", "worker_id": worker_id}
        return {"job": None, "status": "NO_QUEUED_JOB", "worker_id": worker_id}
    manifest_verification = _revalidate_manifest_before_execution(session, job, worker_id)
    if manifest_verification is None:
        return {"job": as_dict(job), "status": "BLOCKED_MANIFEST_INTEGRITY", "worker_id": worker_id}
    parameters = job.parameters_json or {}
    if parameters.get("engine_mode") not in {"demo", "synthetic_demo"}:
        return _fail(session, job, "P2 worker 目前只允許 engine_mode=demo；未執行任意研究命令。")
    root = Path(output_root or settings.research_output_dir).resolve()
    run_dir = root / job.id
    if run_dir.exists():
        return _fail(session, job, "輸出目錄已存在；為保留證據不覆寫既有研究輸出。", output_root=run_dir)
    run_dir.parent.mkdir(parents=True, exist_ok=True)
    try:
        process = run_allowlisted("demo", output_dir=str(run_dir))
        if process.returncode != 0:
            return _fail(session, job, f"研究引擎 demo 失敗：{process.stderr[-3000:]}", output_root=run_dir)
        results_dir = run_dir / "results"
        report_path = results_dir / "report.json"
        if not report_path.is_file():
            return _fail(session, job, "研究引擎完成但缺少 report.json。", output_root=run_dir)
        verify = run_allowlisted("verify", output_dir=str(results_dir))
        if verify.returncode != 0:
            return _fail(session, job, f"verify_outputs.py 失敗：{verify.stderr[-3000:]}", output_root=run_dir)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        verification = json.loads(verify.stdout)
        model_cards_payload = json.loads((results_dir / "model_cards.json").read_text(encoding="utf-8"))
        metrics_payload = json.loads(pd.read_csv(results_dir / "metrics.csv").to_json(orient="records"))
        if report.get("origin") != "SYNTHETIC_ONLY" or report.get("scientific_release") is not False or report.get("prediction_release") is not False:
            return _fail(session, job, "研究引擎輸出未保持 SYNTHETIC_ONLY／release=false，停止回寫。", output_root=run_dir)
        model_cards = [
            {
                "cohort": card.get("cohort"),
                "tier": card.get("tier"),
                "model_type": card.get("model_type"),
                "train_n": card.get("train_n"),
                "selected_C": card.get("selected_C"),
                "feature_count": len(card.get("features", [])),
                "features": card.get("features", []),
                "data_origin": card.get("data_origin"),
                "input_manifest_sha256": card.get("input_manifest_sha256"),
                "trajectory_model_sha256": card.get("trajectory_model_sha256"),
            }
            for card in model_cards_payload
        ]
        job.status = "SUCCEEDED"
        job.heartbeat_at = now_iso()
        job.result_json = {
            "origin": "SYNTHETIC_ONLY", "scientific_release": False, "prediction_release": False,
            "artifact_root": f"storage/p2_runs/{job.id}", "engine_entrypoint": "integrated.py demo",
            "report": {key: report.get(key) for key in ("trajectory_status", "field_bridge_eligible", "lab_development_tanks", "lab_validation_tanks", "field_windows", "trajectory_eligible", "model_comparisons", "elapsed_seconds", "peak_rss_mib")},
            "model_cards": model_cards,
            "metrics": metrics_payload,
            "verification": verification,
        }
        job.error_message = None
        finish_attempt(session, job.id, "SUCCEEDED")
        record_audit_event(
            session, project_id=job.project_id, actor_id=worker_id, actor_role="worker",
            action="ANALYSIS_JOB_SUCCEEDED", resource_type="analysis_job", resource_id=job.id,
            metadata={"artifact_root": f"storage/p2_runs/{job.id}", "origin": "SYNTHETIC_ONLY", "checked_output_files": verification.get("checked_output_files")},
        )
        create_notification(
            session,
            project_id=job.project_id,
            job_id=job.id,
            kind="JOB_DRAFT_READY",
            title="可供檢查的研究草稿",
            message="研究輸出已完成驗證，草稿等待 PI 檢查；目前不可發布。",
            payload={"job_status": "SUCCEEDED", "research_state": "DRAFT_PENDING_PI_REVIEW", "origin": "SYNTHETIC_ONLY", "release_state": "LOCKED"},
        )
        session.commit()
        return {"job": as_dict(job), "stdout_tail": process.stdout[-1000:], "verification": verification, "manifest_verification": manifest_verification}
    except (WorkerRetryableError, subprocess.TimeoutExpired) as exc:
        message = f"P2 worker transient failure：{exc}"
        _schedule_retry(session, job, message, worker_id)
        raise WorkerRetryableError(message) from exc
    except Exception as exc:
        return _fail(session, job, f"P2 worker exception：{exc}", output_root=run_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one queued synthetic research job in an independent process.")
    parser.add_argument("--job-id")
    parser.add_argument("--output-root")
    args = parser.parse_args()
    init_schema()
    with SessionLocal() as session:
        set_session_context(session, "*", worker=True)
        result = run_job_once(session, job_id=args.job_id, output_root=Path(args.output_root) if args.output_root else None)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("job") is None or result["job"].get("status") == "SUCCEEDED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
