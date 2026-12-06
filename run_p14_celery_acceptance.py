"""Run one zero-cost local Celery/RabbitMQ research-job acceptance.

The script creates one synthetic durable job, starts an isolated Celery worker
process, dispatches only that job's outbox row, and waits for the worker to
persist the verified P2 result. It never enables eager mode and never changes
scientific release flags.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select

from backend.p1.config import settings
from backend.p1.db import AnalysisJob, JobAttempt, JobOutbox, Notification, SessionLocal, Snapshot, init_schema, new_id, now_iso, set_session_context
from backend.p3_celery import celery_app
from backend.p3_dispatch import dispatch_pending_once


ROOT = Path(__file__).resolve().parent
P14_QUEUE = "p14-aqua-research"


def _new_job() -> str:
    snapshot_id = new_id("snap")
    job_id = new_id("job")
    with SessionLocal.begin() as session:
        set_session_context(session, "*", worker=True)
        session.add(Snapshot(
            id=snapshot_id,
            project_id="SYNTHETIC-PROJECT",
            name=f"P14 Celery synthetic snapshot {job_id}",
            created_by="p14-acceptance",
            created_at=now_iso(),
            status="FROZEN",
            manifest_json={"origin": "SYNTHETIC_ONLY", "counts": {"observations": 0}},
            manifest_sha256="p14" + "0" * 61,
        ))
        job = AnalysisJob(
            id=job_id,
            project_id="SYNTHETIC-PROJECT",
            snapshot_id=snapshot_id,
            job_type="biostatistics",
            status="QUEUED",
            idempotency_key=f"p14-celery-{job_id}",
            parameters_json={"engine_mode": "demo", "stage": "P14_LOCAL_CELERY"},
            created_by="p14-acceptance",
            created_at=now_iso(),
        )
        session.add(job)
        session.flush()
        from backend.p3_dispatch import enqueue_job

        enqueue_job(session, job)
    return job_id


def _worker_command(hostname: str) -> list[str]:
    return [
        sys.executable,
        "-m",
        "celery",
        "-A",
        "backend.p3_celery.celery_app",
        "worker",
        "--loglevel=WARNING",
        f"--queues={P14_QUEUE}",
        "--concurrency=1",
        "--pool=solo",
        f"--hostname=p14@{hostname}",
    ]


def _wait_for_worker(process: subprocess.Popen[str], hostname: str, timeout: int = 30) -> dict[str, Any]:
    if celery_app is None:
        raise RuntimeError("Celery 套件未安裝。")
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            output = (process.stdout.read() if process.stdout else "")[-2000:]
            raise RuntimeError(f"Celery worker terminated before handshake: {output}")
        response = celery_app.control.inspect(timeout=1).ping() or {}
        matching = {name: payload for name, payload in response.items() if name.startswith("p14@")}
        if matching:
            return matching
        time.sleep(1)
    raise TimeoutError(f"Timed out waiting for p14@{hostname} Celery worker handshake.")


def _wait_for_result(job_id: str, timeout: int = 120) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with SessionLocal() as session:
            job = session.get(AnalysisJob, job_id)
            if job and job.status in {"SUCCEEDED", "FAILED"}:
                attempt = session.scalar(select(JobAttempt).where(JobAttempt.job_id == job_id).order_by(JobAttempt.attempt_no.desc()).limit(1))
                outbox = session.scalar(select(JobOutbox).where(JobOutbox.job_id == job_id).limit(1))
                notification = session.scalar(select(Notification).where(Notification.job_id == job_id).order_by(Notification.created_at.desc()).limit(1))
                return {
                    "job": job,
                    "attempt": attempt,
                    "outbox": outbox,
                    "notification": notification,
                }
        time.sleep(1)
    raise TimeoutError(f"Timed out waiting for Celery result for {job_id}.")


def main() -> int:
    if not settings.synthetic_mode:
        raise RuntimeError("P14 acceptance is local synthetic-only; set SYNTHETIC_MODE=true.")
    if celery_app is None:
        raise RuntimeError("P14 acceptance requires Celery dependency.")
    if settings.celery_task_always_eager:
        raise RuntimeError("P14 acceptance requires CELERY_TASK_ALWAYS_EAGER=false.")
    init_schema()
    hostname = socket.gethostname()
    job_id = _new_job()
    worker_env = os.environ.copy()
    worker = subprocess.Popen(
        _worker_command(hostname),
        cwd=ROOT,
        env=worker_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        handshake = _wait_for_worker(worker, hostname)
        with SessionLocal() as session:
            set_session_context(session, "*", worker=True)
            dispatch = dispatch_pending_once(session, limit=1, job_id=job_id, queue=P14_QUEUE)
        completed = _wait_for_result(job_id)
        job = completed["job"]
        attempt = completed["attempt"]
        outbox = completed["outbox"]
        notification = completed["notification"]
        result = job.result_json or {}
        passed = (
            dispatch["dispatched"] == 1
            and job.status == "SUCCEEDED"
            and outbox is not None
            and outbox.status == "DISPATCHED"
            and attempt is not None
            and attempt.status == "SUCCEEDED"
            and attempt.worker_id.startswith("celery:")
            and notification is not None
            and notification.kind == "JOB_DRAFT_READY"
            and result.get("origin") == "SYNTHETIC_ONLY"
            and result.get("scientific_release") is False
            and result.get("prediction_release") is False
        )
        payload = {
            "status": "PASS" if passed else "FAIL",
            "scope": "LOCAL_ONLY_NOT_CLOUD_ACCEPTANCE",
            "job_id": job_id,
            "celery_handshake": handshake,
            "dispatch": dispatch,
            "job_status": job.status,
            "outbox_status": outbox.status if outbox else None,
            "attempt": {"status": attempt.status, "worker_id": attempt.worker_id} if attempt else None,
            "notification": notification.kind if notification else None,
            "release": {
                "origin": result.get("origin"),
                "scientific_release": result.get("scientific_release"),
                "prediction_release": result.get("prediction_release"),
                "release_state": "LOCKED",
            },
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        return 0 if passed else 1
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=15)
        except subprocess.TimeoutExpired:
            worker.kill()


if __name__ == "__main__":
    raise SystemExit(main())
