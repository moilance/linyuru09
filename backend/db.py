"""Small SQLite persistence layer for uploaded datasets and analysis artifacts."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


ROOT = Path(__file__).resolve().parents[1]


def database_path() -> Path:
    configured = os.getenv("AQUA_DB_PATH")
    return Path(configured).expanduser() if configured else ROOT / "platform.db"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS datasets (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                file_type TEXT NOT NULL,
                content_sha256 TEXT NOT NULL,
                row_count INTEGER NOT NULL,
                columns_json TEXT NOT NULL,
                storage_path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'READY'
            );

            CREATE TABLE IF NOT EXISTS dataset_rows (
                dataset_id TEXT NOT NULL,
                row_index INTEGER NOT NULL,
                row_json TEXT NOT NULL,
                PRIMARY KEY (dataset_id, row_index),
                FOREIGN KEY (dataset_id) REFERENCES datasets(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS analysis_runs (
                id TEXT PRIMARY KEY,
                dataset_id TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                target_column TEXT,
                feature_columns_json TEXT NOT NULL,
                status TEXT NOT NULL,
                result_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (dataset_id) REFERENCES datasets(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS iot_observations (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                farm_id TEXT,
                pond_id TEXT,
                observed_at TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_datasets_tenant_created
                ON datasets(tenant_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_analyses_tenant_created
                ON analysis_runs(tenant_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_iot_tenant_observed
                ON iot_observations(tenant_id, observed_at DESC);
            """
        )


def insert_dataset(metadata: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    with connection() as conn:
        conn.execute(
            """
            INSERT INTO datasets
            (id, tenant_id, filename, file_type, content_sha256, row_count,
             columns_json, storage_path, created_at, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                metadata["id"], metadata["tenant_id"], metadata["filename"],
                metadata["file_type"], metadata["content_sha256"], metadata["row_count"],
                json.dumps(metadata["columns"], ensure_ascii=False), metadata["storage_path"],
                metadata["created_at"], metadata.get("status", "READY"),
            ),
        )
        conn.executemany(
            "INSERT INTO dataset_rows(dataset_id, row_index, row_json) VALUES (?, ?, ?)",
            [
                (metadata["id"], index, json.dumps(row, ensure_ascii=False, default=str))
                for index, row in enumerate(rows)
            ],
        )


def list_datasets(tenant_id: str) -> list[dict[str, Any]]:
    with connection() as conn:
        rows = conn.execute(
            "SELECT * FROM datasets WHERE tenant_id = ? ORDER BY created_at DESC", (tenant_id,)
        ).fetchall()
    return [_dataset_row(row) for row in rows]


def get_dataset(dataset_id: str, tenant_id: str) -> dict[str, Any] | None:
    with connection() as conn:
        row = conn.execute(
            "SELECT * FROM datasets WHERE id = ? AND tenant_id = ?", (dataset_id, tenant_id)
        ).fetchone()
    return _dataset_row(row) if row else None


def get_dataset_rows(dataset_id: str, tenant_id: str) -> list[dict[str, Any]]:
    if not get_dataset(dataset_id, tenant_id):
        return []
    with connection() as conn:
        rows = conn.execute(
            "SELECT row_json FROM dataset_rows WHERE dataset_id = ? ORDER BY row_index", (dataset_id,)
        ).fetchall()
    return [json.loads(row["row_json"]) for row in rows]


def insert_analysis(run: dict[str, Any]) -> None:
    with connection() as conn:
        conn.execute(
            """
            INSERT INTO analysis_runs
            (id, dataset_id, tenant_id, target_column, feature_columns_json,
             status, result_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run["id"], run["dataset_id"], run["tenant_id"], run.get("target_column"),
                json.dumps(run.get("feature_columns", []), ensure_ascii=False), run["status"],
                json.dumps(run["result"], ensure_ascii=False, default=str), run["created_at"],
            ),
        )


def list_analyses(tenant_id: str, limit: int = 20) -> list[dict[str, Any]]:
    with connection() as conn:
        rows = conn.execute(
            "SELECT * FROM analysis_runs WHERE tenant_id = ? ORDER BY created_at DESC LIMIT ?",
            (tenant_id, limit),
        ).fetchall()
    return [_analysis_row(row) for row in rows]


def get_analysis(run_id: str, tenant_id: str) -> dict[str, Any] | None:
    with connection() as conn:
        row = conn.execute(
            "SELECT * FROM analysis_runs WHERE id = ? AND tenant_id = ?", (run_id, tenant_id)
        ).fetchone()
    return _analysis_row(row) if row else None


def insert_iot_observation(observation: dict[str, Any]) -> None:
    with connection() as conn:
        conn.execute(
            """
            INSERT INTO iot_observations
            (id, tenant_id, device_id, farm_id, pond_id, observed_at,
             payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                observation["id"], observation["tenant_id"], observation["device_id"],
                observation.get("farm_id"), observation.get("pond_id"), observation["observed_at"],
                json.dumps(observation["payload"], ensure_ascii=False, default=str), observation["created_at"],
            ),
        )


def list_iot_observations(tenant_id: str, limit: int = 100) -> list[dict[str, Any]]:
    with connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM iot_observations
            WHERE tenant_id = ? ORDER BY observed_at DESC LIMIT ?
            """, (tenant_id, limit)
        ).fetchall()
    return [
        {
            "id": row["id"], "tenant_id": row["tenant_id"], "device_id": row["device_id"],
            "farm_id": row["farm_id"], "pond_id": row["pond_id"], "observed_at": row["observed_at"],
            "payload": json.loads(row["payload_json"]), "created_at": row["created_at"],
        }
        for row in rows
    ]


def _dataset_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"], "tenant_id": row["tenant_id"], "filename": row["filename"],
        "file_type": row["file_type"], "content_sha256": row["content_sha256"],
        "row_count": row["row_count"], "columns": json.loads(row["columns_json"]),
        "storage_path": row["storage_path"], "created_at": row["created_at"], "status": row["status"],
    }


def _analysis_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"], "dataset_id": row["dataset_id"], "tenant_id": row["tenant_id"],
        "target_column": row["target_column"], "feature_columns": json.loads(row["feature_columns_json"]),
        "status": row["status"], "result": json.loads(row["result_json"]), "created_at": row["created_at"],
    }
