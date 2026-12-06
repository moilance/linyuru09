from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class Measurement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel_id: str = Field(min_length=1, max_length=120)
    variable_code: str = Field(min_length=1, max_length=80)
    value: Optional[float] = None
    unit: str = Field(min_length=1, max_length=40)


class IoTEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: str = Field(min_length=1, max_length=32)
    device_id: str = Field(min_length=1, max_length=120)
    event_id: str = Field(min_length=1, max_length=160)
    sequence_no: int = Field(ge=0, le=2_147_483_647)
    observed_at: str
    measurements: list[Measurement] = Field(min_length=1, max_length=100)
    firmware_version: str = Field(min_length=1, max_length=80)


class ImportPreflightMeta(BaseModel):
    purpose: Literal["monitoring", "study", "addendum"] = "monitoring"
    project_id: str = "SYNTHETIC-PROJECT"
    farm_id: Optional[str] = None
    pond_id: Optional[str] = None
    cycle_id: Optional[str] = None
    study_id: Optional[str] = None
    mapping_version: str = "p1-contract-v1"


class SubmitImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    acknowledge_preview: bool = False


class QCReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["PASS", "REJECT"]
    reason: str = Field(min_length=10, max_length=2000)


class FreezeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    import_ids: list[str] = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    approval_note: str = Field(min_length=10, max_length=2000)


class SnapshotSelectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    import_ids: list[str] = Field(min_length=1, max_length=100)


class AnalysisJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_id: str
    job_type: Literal["biostatistics", "evolution", "ml"]
    idempotency_key: str = Field(min_length=1, max_length=160)
    parameters: dict[str, Any] = Field(default_factory=dict)


class ReviewDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["APPROVE", "RETURN"]
    reason: str = Field(min_length=10, max_length=2000)


class RevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: str = Field(min_length=1, max_length=160)
    reason: str = Field(min_length=10, max_length=2000)
    snapshot_id: Optional[str] = None
    job_type: Optional[Literal["biostatistics", "evolution", "ml"]] = None
    parameters: dict[str, Any] = Field(default_factory=dict)

