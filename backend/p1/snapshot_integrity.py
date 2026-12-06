"""Server-side snapshot manifest integrity verification shared by API and workers."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import Principal
from .db import Artifact, ImportBatch, Observation, Snapshot, json_hash


def _verify_snapshot_manifest(snapshot: Snapshot, principal: Principal, session: Session) -> dict[str, Any]:
    """Recompute an immutable snapshot manifest against persisted sources and observations.

    This is the single integrity verifier used by the read-only verification API,
    research-job creation, and worker admission.  All three paths therefore make
    the same decision from the persisted database state.
    """
    manifest = snapshot.manifest_json or {}
    import_ids = list(manifest.get("import_ids") or [])
    observation_ids = list(manifest.get("observation_ids") or [])
    batches = [session.get(ImportBatch, item) for item in import_ids]
    if any(item is None for item in batches):
        raise HTTPException(status_code=409, detail="snapshot manifest 引用的匯入批次已不存在。")
    if principal.farm_id and any(item.farm_id != principal.farm_id for item in batches if item):
        raise HTTPException(status_code=404, detail="snapshot 不在目前 farm scope。")

    recomputed_hash = json_hash(manifest)
    source_hashes = list(manifest.get("source_sha256") or manifest.get("artifact_sha256") or [])
    source_rows: list[dict[str, Any]] = []
    source_ok = True
    for batch in batches:
        artifact = session.get(Artifact, batch.artifact_id)
        artifact_hash = artifact.sha256 if artifact else None
        row_ok = bool(artifact and artifact_hash and artifact_hash in source_hashes)
        source_ok = source_ok and row_ok
        source_rows.append({
            "import_id": batch.id, "artifact_id": artifact.id if artifact else None,
            "filename": artifact.filename if artifact else None, "sha256": artifact_hash,
            "present": bool(artifact), "hash_match": row_ok,
        })

    observations = list(session.scalars(select(Observation).where(Observation.project_id == principal.project_id, Observation.id.in_(observation_ids)).order_by(Observation.id))) if observation_ids else []
    actual_observation_ids = {item.id for item in observations}
    expected_observation_ids = set(observation_ids)
    manifest_counts = manifest.get("counts") or {}
    checks = [
        {"code": "MANIFEST_HASH", "label": "Manifest SHA-256", "status": "PASS" if recomputed_hash == snapshot.manifest_sha256 else "BLOCKED", "actual": recomputed_hash, "required": snapshot.manifest_sha256, "detail": "儲存中的 manifest 重新計算後必須與 snapshot manifest_sha256 相同。"},
        {"code": "SOURCE_ARTIFACTS", "label": "Source artifacts", "status": "PASS" if source_ok and len(source_hashes) == len(batches) else "BLOCKED", "actual": source_rows, "required": "每個 import 都存在且 SHA-256 相符", "detail": "每個匯入批次都必須仍可回溯到原始 artifact；不接受只保留 observation 而遺失來源。"},
        {"code": "OBSERVATION_IDS", "label": "Observation IDs", "status": "PASS" if actual_observation_ids == expected_observation_ids else "BLOCKED", "actual": len(actual_observation_ids), "required": len(expected_observation_ids), "detail": "manifest 列出的 observation IDs 必須仍存在於同一 project scope。"},
        {"code": "OBSERVATION_COUNT", "label": "Observation count", "status": "PASS" if len(observations) == int(manifest_counts.get("observations", -1)) else "BLOCKED", "actual": len(observations), "required": manifest_counts.get("observations"), "detail": "manifest count 必須與目前可重建的 observation rows 相同。"},
    ]
    return {
        "snapshot": {"id": snapshot.id, "name": snapshot.name, "status": snapshot.status, "created_by": snapshot.created_by, "created_at": snapshot.created_at, "project_id": snapshot.project_id},
        "verification_status": "PASS" if all(check["status"] == "PASS" for check in checks) else "BLOCKED",
        "ready_for_research": all(check["status"] == "PASS" for check in checks),
        "manifest_sha256": snapshot.manifest_sha256,
        "recomputed_manifest_sha256": recomputed_hash,
        "manifest": manifest,
        "checks": checks,
        "source_rows": source_rows,
        "scope": principal.project_id,
        "source": "persisted snapshot manifest + database artifact/observation query",
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }
