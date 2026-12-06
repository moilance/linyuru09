from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Boolean, Float, Integer, String, Text, UniqueConstraint, create_engine, event, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.types import JSON

from .config import settings


class Base(DeclarativeBase):
    pass


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)


class Farm(Base):
    __tablename__ = "farms"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)


class Pond(Base):
    __tablename__ = "ponds"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    farm_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)


class Cycle(Base):
    __tablename__ = "cycles"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    pond_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)


class Study(Base):
    __tablename__ = "studies"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", nullable=False)


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    farm_id: Mapped[str] = mapped_column(String(80), nullable=False)
    pond_id: Mapped[str] = mapped_column(String(80), nullable=False)
    cycle_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)
    calibration_version: Mapped[str] = mapped_column(String(80), default="UNVERIFIED", nullable=False)
    synthetic_only: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Artifact(Base):
    __tablename__ = "source_artifacts"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(12), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    received_at: Mapped[str] = mapped_column(String(40), nullable=False)
    received_by: Mapped[str] = mapped_column(String(120), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ImportBatch(Base):
    __tablename__ = "import_batches"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    farm_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    pond_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    cycle_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    study_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    artifact_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    mapping_version: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PREFLIGHTED", nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    submitted_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    submitted_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    duplicate_of: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    preview_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    qc_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class Observation(Base):
    __tablename__ = "observations"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    farm_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    pond_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    cycle_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    study_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    source_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    artifact_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    import_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    device_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(160), nullable=False)
    sequence_no: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    channel_id: Mapped[str] = mapped_column(String(120), nullable=False)
    variable_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(40), nullable=False)
    observed_at_utc: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    observed_at_raw: Mapped[str] = mapped_column(String(120), nullable=False)
    offset_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    received_at: Mapped[str] = mapped_column(String(40), nullable=False)
    available_at: Mapped[str] = mapped_column(String(40), nullable=False)
    qc_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    qc_status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    qc_reasons: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    source_row_no: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    calibration_version: Mapped[str] = mapped_column(String(80), default="UNVERIFIED", nullable=False)
    mapping_version: Mapped[str] = mapped_column(String(80), nullable=False)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)


class QCFlag(Base):
    __tablename__ = "qc_flags"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    import_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    observation_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="OPEN", nullable=False)


class Snapshot(Base):
    __tablename__ = "dataset_snapshots"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="FROZEN", nullable=False)
    manifest_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)


class AnalysisJob(Base):
    __tablename__ = "analysis_jobs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    snapshot_id: Mapped[str] = mapped_column(String(40), nullable=False)
    job_type: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="QUEUED", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    parameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    revision_of_job_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    revision_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    revision_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    claimed_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    heartbeat_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    result_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (UniqueConstraint("project_id", "snapshot_id", "job_type", "idempotency_key", name="uq_job_scope"),)


class JobOutbox(Base):
    __tablename__ = "job_outbox"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, index=True)
    task_name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[str] = mapped_column(String(40), nullable=False)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    dispatched_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)


class SchedulerLease(Base):
    __tablename__ = "scheduler_leases"
    name: Mapped[str] = mapped_column(String(120), primary_key=True)
    holder_id: Mapped[str] = mapped_column(String(160), nullable=False)
    lease_until: Mapped[str] = mapped_column(String(40), nullable=False)
    heartbeat_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)


class JobAttempt(Base):
    __tablename__ = "job_attempts"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    worker_id: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    started_at: Mapped[str] = mapped_column(String(40), nullable=False)
    heartbeat_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    finished_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class JobDeadLetter(Base):
    """Durable quarantine record for work that cannot be safely retried."""

    __tablename__ = "job_dead_letters"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, index=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="OPEN", nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    resolved_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)


class Notification(Base):
    """Project-scoped notification center records."""

    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="UNREAD", nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    read_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    __table_args__ = (UniqueConstraint("job_id", "kind", name="uq_notification_job_kind"),)


class ReviewDecision(Base):
    """Append-only PI decision for one verified research draft."""

    __tablename__ = "review_decisions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String(120), nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    result_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class AuditEvent(Base):
    """Append-only, project-scoped record of sensitive platform actions."""

    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(120), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(40), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(160), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)


def _engine():
    kwargs: dict[str, Any] = {"future": True, "pool_pre_ping": True}
    if settings.database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(settings.database_url, **kwargs)


engine = _engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


@event.listens_for(Session, "after_begin")
def _apply_rls_context_after_begin(session: Session, transaction: Any, connection: Any) -> None:
    """Reapply transaction-local RLS context after every commit/rollback boundary."""
    if not settings.database_url.startswith("postgres"):
        return
    connection.execute(
        text("SELECT set_config('app.project_id', :project_id, true)"),
        {"project_id": session.info.get("rls_project_id", "")},
    )
    connection.execute(
        text("SELECT set_config('app.is_worker', :is_worker, true)"),
        {"is_worker": "true" if session.info.get("rls_worker", False) else "false"},
    )


def init_schema() -> None:
    # PostgreSQL schema is migration-owned. The runtime app role must not have
    # DDL privileges; SQLite remains self-contained for local tests.
    if settings.database_url.startswith("sqlite"):
        Base.metadata.create_all(engine)
    with SessionLocal.begin() as session:
        if settings.database_url.startswith("postgres") and settings.synthetic_mode:
            # Synthetic fixtures are trusted, server-created data. Keep this
            # narrow initialization transaction separate from user requests;
            # normal API sessions still use project-scoped, non-worker RLS.
            set_session_context(session, "*", worker=True)
        _seed(session)


def set_session_context(session: Session, project_id: Optional[str] = None, *, worker: bool = False) -> None:
    """Set PostgreSQL RLS context for the current transaction/request."""
    session.info["rls_project_id"] = project_id or ""
    session.info["rls_worker"] = worker
    if not settings.database_url.startswith("postgres"):
        return
    session.execute(text("SELECT set_config('app.project_id', :project_id, true)"), {"project_id": project_id or ""})
    session.execute(text("SELECT set_config('app.is_worker', :is_worker, true)"), {"is_worker": "true" if worker else "false"})


def _seed(session: Session) -> None:
    if not settings.synthetic_mode:
        return
    if session.get(Project, "SYNTHETIC-PROJECT") is None:
        session.add(Project(id="SYNTHETIC-PROJECT", name="Synthetic validation project"))
        session.add(Farm(id="SYN-FARM-01", project_id="SYNTHETIC-PROJECT", name="Synthetic farm"))
        session.add(Pond(id="SYN-POND-01", farm_id="SYN-FARM-01", name="Synthetic pond"))
        session.add(Cycle(id="SYN-CYCLE-01", pond_id="SYN-POND-01", name="Synthetic cycle"))
        session.add(Study(id="SYN-STUDY-P1", project_id="SYNTHETIC-PROJECT", name="P1 intake study"))
        session.add(Device(
            id="SYN-DEVICE-001", project_id="SYNTHETIC-PROJECT", farm_id="SYN-FARM-01",
            pond_id="SYN-POND-01", cycle_id="SYN-CYCLE-01",
            token_hash=hashlib.sha256(b"synthetic-token").hexdigest(),
            calibration_version="SYNTHETIC_ONLY", synthetic_only=True,
        ))


def as_dict(obj: Any) -> dict[str, Any]:
    return {column.name: getattr(obj, column.name) for column in obj.__table__.columns}


def get_session() -> Session:
    return SessionLocal()


def json_hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def compute_audit_event_hash(
    *,
    event_id: str,
    project_id: str,
    actor_id: str,
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: str,
    reason: Optional[str],
    metadata: dict[str, Any],
    created_at: str,
) -> str:
    return json_hash({
        "id": event_id, "project_id": project_id, "actor_id": actor_id,
        "actor_role": actor_role, "action": action, "resource_type": resource_type,
        "resource_id": resource_id, "reason": reason, "metadata": metadata,
        "created_at": created_at,
    })


def create_notification(
    session: Session,
    *,
    project_id: str,
    job_id: str,
    kind: str,
    title: str,
    message: str,
    payload: Optional[dict[str, Any]] = None,
) -> Notification:
    """Create one idempotent, project-scoped notification for a job state."""
    existing = session.scalar(
        select(Notification).where(Notification.job_id == job_id, Notification.kind == kind)
    )
    if existing is not None:
        return existing
    notification = Notification(
        id=new_id("note"), project_id=project_id, job_id=job_id, kind=kind,
        status="UNREAD", title=title, message=message, created_at=now_iso(),
        payload_json=payload or {},
    )
    session.add(notification)
    session.flush()
    return notification


def record_audit_event(
    session: Session,
    *,
    project_id: str,
    actor_id: str,
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: str,
    reason: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> AuditEvent:
    """Write a redacted, hash-linked audit event in the same transaction as its action."""
    safe_metadata = metadata or {}
    event_id = new_id("audit")
    created_at = now_iso()
    event = AuditEvent(
        id=event_id, project_id=project_id, actor_id=actor_id, actor_role=actor_role,
        action=action, resource_type=resource_type, resource_id=resource_id,
        reason=reason, metadata_json=safe_metadata, created_at=created_at,
        event_hash=compute_audit_event_hash(
            event_id=event_id, project_id=project_id, actor_id=actor_id, actor_role=actor_role,
            action=action, resource_type=resource_type, resource_id=resource_id,
            reason=reason, metadata=safe_metadata, created_at=created_at,
        ),
    )
    session.add(event)
    session.flush()
    return event

