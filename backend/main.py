"""FastAPI application for data ingestion, analysis, prediction, and IoT intake."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from . import db
from .analysis import dataframe_from_rows, run_analysis


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
UPLOAD_DIR = ROOT / "storage" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="智慧養殖科研與數據平台 API",
    version="1.0.0",
    description="資料上傳、SQLite 保存、統計摘要、基線預測與 IoT 接收接口。",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
templates = Jinja2Templates(directory=str(ROOT))
db.init_db()


class AnalysisRequest(BaseModel):
    dataset_id: str
    target_column: Optional[str] = None
    feature_columns: List[str] = Field(default_factory=list)
    test_size: float = Field(default=0.25, ge=0.2, le=0.4)


class IoTObservation(BaseModel):
    device_id: str
    farm_id: Optional[str] = None
    pond_id: Optional[str] = None
    observed_at: str
    values: Dict[str, Any] = Field(default_factory=dict)
    metadata: Dict[str, Any] = Field(default_factory=dict)


@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="index.html", context={"api_base": ""})


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "aquaculture-research-platform",
        "database": str(db.database_path()),
        "capabilities": ["csv_upload", "xlsx_upload", "statistics", "baseline_prediction", "iot_ingest"],
    }


@app.get("/api/dashboard")
def dashboard(x_tenant_id: str = Header(default="default")) -> dict[str, Any]:
    tenant_id = clean_tenant(x_tenant_id)
    return {
        "snapshot": load_snapshot(),
        "datasets": db.list_datasets(tenant_id),
        "analyses": db.list_analyses(tenant_id, limit=10),
        "iot_observations": db.list_iot_observations(tenant_id, limit=8),
        "backend": {"tenant_id": tenant_id, "mode": "local_sqlite", "upload_limit_mb": 25},
    }


@app.get("/api/datasets")
def datasets(x_tenant_id: str = Header(default="default")) -> list[dict[str, Any]]:
    return db.list_datasets(x_tenant_id)


@app.post("/api/upload_data")
async def upload_data(
    file: UploadFile = File(...),
    x_tenant_id: str = Header(default="default"),
) -> dict[str, Any]:
    filename = Path(file.filename or "upload.csv").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".csv", ".xlsx", ".xls"}:
        raise HTTPException(status_code=415, detail="只接受 CSV、XLSX 或 XLS 檔案。")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="上傳檔案是空的。")
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="單檔上限為 25 MB。")
    try:
        frame = read_tabular(content, suffix)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"無法解析資料檔：{exc}") from exc
    if frame.empty or len(frame.columns) == 0:
        raise HTTPException(status_code=400, detail="資料表沒有可用資料或欄位。")
    if len(frame.columns) > 200:
        raise HTTPException(status_code=400, detail="欄位數超過 200，請先整理資料契約。")

    dataset_id = uuid.uuid4().hex[:16]
    content_hash = hashlib.sha256(content).hexdigest()
    stored_path = UPLOAD_DIR / f"{dataset_id}{suffix}"
    stored_path.write_bytes(content)
    rows = json.loads(frame.where(pd.notna(frame), None).to_json(orient="records", date_format="iso"))
    metadata = {
        "id": dataset_id,
        "tenant_id": clean_tenant(x_tenant_id),
        "filename": filename,
        "file_type": suffix.lstrip("."),
        "content_sha256": content_hash,
        "row_count": int(len(frame)),
        "columns": [str(column) for column in frame.columns],
        "storage_path": str(stored_path),
        "created_at": db.utc_now(),
    }
    db.insert_dataset(metadata, rows)
    return {
        "dataset": db.get_dataset(dataset_id, metadata["tenant_id"]),
        "validation": validate_frame(frame),
        "next_step": "POST /api/analyze，指定 dataset_id 與可選的 target_column。",
    }


@app.get("/api/datasets/{dataset_id}")
def dataset_detail(dataset_id: str, x_tenant_id: str = Header(default="default")) -> dict[str, Any]:
    tenant_id = clean_tenant(x_tenant_id)
    dataset = db.get_dataset(dataset_id, tenant_id)
    if not dataset:
        raise HTTPException(status_code=404, detail="找不到資料集或無權限查看。")
    rows = db.get_dataset_rows(dataset_id, tenant_id)
    return {"dataset": dataset, "validation": validate_frame(dataframe_from_rows(rows))}


@app.post("/api/analyze")
def analyze(request: AnalysisRequest, x_tenant_id: str = Header(default="default")) -> dict[str, Any]:
    tenant_id = clean_tenant(x_tenant_id)
    dataset = db.get_dataset(request.dataset_id, tenant_id)
    if not dataset:
        raise HTTPException(status_code=404, detail="找不到資料集或無權限查看。")
    rows = db.get_dataset_rows(request.dataset_id, tenant_id)
    result = run_analysis(
        dataframe_from_rows(rows),
        target_column=request.target_column,
        feature_columns=request.feature_columns,
        test_size=request.test_size,
    )
    run = {
        "id": uuid.uuid4().hex[:16], "dataset_id": request.dataset_id, "tenant_id": tenant_id,
        "target_column": request.target_column, "feature_columns": request.feature_columns,
        "status": "COMPLETED", "result": result, "created_at": db.utc_now(),
    }
    db.insert_analysis(run)
    return db.get_analysis(run["id"], tenant_id)


@app.get("/api/analyses")
def analyses(x_tenant_id: str = Header(default="default")) -> list[dict[str, Any]]:
    return db.list_analyses(clean_tenant(x_tenant_id))


@app.get("/api/analyses/{run_id}")
def analysis_detail(run_id: str, x_tenant_id: str = Header(default="default")) -> dict[str, Any]:
    result = db.get_analysis(run_id, clean_tenant(x_tenant_id))
    if not result:
        raise HTTPException(status_code=404, detail="找不到分析結果或無權限查看。")
    return result


@app.post("/api/iot/observations")
def iot_observation(payload: IoTObservation, x_tenant_id: str = Header(default="default")) -> dict[str, Any]:
    observation = {
        "id": uuid.uuid4().hex[:16], "tenant_id": clean_tenant(x_tenant_id),
        "device_id": payload.device_id, "farm_id": payload.farm_id, "pond_id": payload.pond_id,
        "observed_at": payload.observed_at,
        "payload": {"values": payload.values, "metadata": payload.metadata},
        "created_at": db.utc_now(),
    }
    db.insert_iot_observation(observation)
    return observation


@app.get("/api/iot/observations")
def iot_observations(
    limit: int = Query(default=100, ge=1, le=500),
    x_tenant_id: str = Header(default="default"),
) -> list[dict[str, Any]]:
    return db.list_iot_observations(clean_tenant(x_tenant_id), limit=limit)


def read_tabular(content: bytes, suffix: str) -> pd.DataFrame:
    if suffix == ".csv":
        for encoding in ("utf-8-sig", "utf-8", "big5"):
            try:
                return pd.read_csv(io.BytesIO(content), encoding=encoding)
            except UnicodeDecodeError:
                continue
        raise ValueError("CSV 編碼不是 UTF-8 或 Big5")
    return pd.read_excel(io.BytesIO(content))


def validate_frame(frame: pd.DataFrame) -> dict[str, Any]:
    return {
        "rows": int(len(frame)), "columns": int(len(frame.columns)),
        "column_names": [str(column) for column in frame.columns],
        "duplicate_rows": int(frame.duplicated().sum()),
        "missing_cells": int(frame.isna().sum().sum()),
        "numeric_columns": [str(column) for column in frame.select_dtypes(include=["number"]).columns],
        "warnings": ["目前只做結構與缺值檢查；正式研究仍需依 DATA_CONTRACT、SOP、權利與核准紀錄驗證。"],
    }


def load_snapshot() -> dict[str, Any]:
    def read_json(name: str) -> Any:
        path = DATA_DIR / name
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def read_csv(name: str) -> list[dict[str, str]]:
        path = DATA_DIR / name
        if not path.exists():
            return []
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))

    return {
        "report": read_json("report.json"), "metrics": read_csv("metrics.csv"),
        "coverage": read_csv("coverage.csv"), "policy": read_csv("policy_summary.csv"),
        "lab": read_json("lab_primary.json"), "trajectory": read_json("trajectory_model.json"),
        "protocol": read_json("protocol.json"),
    }


def clean_tenant(value: str) -> str:
    value = (value or "default").strip()
    return value[:80] or "default"


# Keep the existing frontend assets available when the backend serves the page.
app.mount("/assets", StaticFiles(directory=str(ROOT)), name="assets")
app.mount("/", StaticFiles(directory=str(ROOT), html=True), name="frontend")
