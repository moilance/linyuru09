from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from .contracts import IoTEvent
from .db import Artifact, ImportBatch, Observation, QCFlag, new_id, now_iso


VARIABLE_ALIASES: dict[str, str] = {
    "salinity": "salinity", "salinity_g_kg": "salinity", "salinity_ppt": "salinity",
    "salt": "salinity", "鹽度": "salinity",
    "do": "do", "do_mg_l": "do", "dissolved_oxygen": "do", "dissolved_oxygen_mg_l": "do", "oxygen": "do", "溶氧": "do",
    "temperature": "temperature", "temperature_c": "temperature", "temp": "temperature", "water_temp": "temperature", "水溫": "temperature",
    "ph": "ph", "p_h": "ph",
    "turbidity": "turbidity", "turbidity_ntu": "turbidity", "ntu": "turbidity", "濁度": "turbidity",
    "nitrate": "nitrate", "nitrate_mg_l": "nitrate", "no3": "nitrate", "硝酸鹽": "nitrate",
}
UNIT_ALIASES: dict[str, dict[str, tuple[str, float]]] = {
    "salinity": {"g/kg": ("g/kg", 1.0), "gkg": ("g/kg", 1.0), "ppt": ("g/kg", 1.0)},
    "do": {"mg/l": ("mg/L", 1.0), "mg_l": ("mg/L", 1.0), "mg/liter": ("mg/L", 1.0)},
    "temperature": {"c": ("degC", 1.0), "°c": ("degC", 1.0), "degc": ("degC", 1.0)},
    "ph": {"ph": ("pH", 1.0), "unitless": ("pH", 1.0)},
    "turbidity": {"ntu": ("NTU", 1.0)},
    "nitrate": {"mg/l": ("mg/L", 1.0), "mg_l": ("mg/L", 1.0), "mg/liter": ("mg/L", 1.0)},
}
DEFAULT_UNIT = {"salinity": "g/kg", "do": "mg/L", "temperature": "degC", "ph": "pH", "turbidity": "NTU", "nitrate": "mg/L"}
FIELD_ALIASES: dict[str, set[str]] = {
    "observed_at": {"observed_at", "timestamp", "datetime", "observed_time", "time"},
    "device_id": {"device_id", "device", "sensor_id"},
    "event_id": {"event_id", "event", "record_id"},
    "sequence_no": {"sequence_no", "sequence", "seq"},
    "variable_code": {"variable_code", "variable", "metric", "measurement"},
    "value": {"value", "reading", "measurement_value"},
    "unit": {"unit", "units"},
    "channel_id": {"channel_id", "channel", "sensor_channel"},
    "farm_id": {"farm_id", "farm"},
    "pond_id": {"pond_id", "pond"},
    "cycle_id": {"cycle_id", "cycle"},
}


@dataclass
class Inspection:
    frame: pd.DataFrame
    formula_cells: int
    macro_present: bool
    archive_path_issue: bool


def normalize_header(value: Any) -> str:
    text = str(value).replace("\ufeff", "").strip().casefold()
    text = re.sub(r"[\s./()\[\]-]+", "_", text)
    return text.strip("_")


def inspect_artifact(content: bytes, suffix: str) -> Inspection:
    if suffix == ".csv":
        last: Exception | None = None
        for encoding in ("utf-8-sig", "utf-8", "big5"):
            try:
                frame = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False, encoding=encoding)
                break
            except UnicodeDecodeError as exc:
                last = exc
        else:
            raise ValueError(f"CSV 編碼無法辨識：{last}")
        return Inspection(frame=frame, formula_cells=0, macro_present=False, archive_path_issue=False)
    if suffix != ".xlsx":
        raise ValueError("P1 僅接受 UTF-8/BOM CSV 或無巨集 XLSX；XLS 不在允許清單。")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = archive.namelist()
            archive_path_issue = any(name.startswith("/") or ".." in Path(name).parts for name in names)
            macro_present = any(name.lower().endswith("vbaProject.bin") for name in names)
            compressed = sum(max(info.compress_size, 1) for info in archive.infolist())
            uncompressed = sum(info.file_size for info in archive.infolist())
            if compressed and uncompressed / compressed > 100:
                raise ValueError("XLSX 壓縮比例過高，疑似壓縮炸彈。")
            # Formula cells are detected from worksheet XML without executing Excel.
            formula_cells = sum(archive.read(name).count(b"<f") for name in names if name.startswith("xl/worksheets/") and name.endswith(".xml"))
    except zipfile.BadZipFile as exc:
        raise ValueError("XLSX 不是有效的 ZIP/Office 檔案。") from exc
    frame = pd.read_excel(io.BytesIO(content), dtype=str, keep_default_na=False, engine="openpyxl")
    return Inspection(frame=frame, formula_cells=formula_cells, macro_present=macro_present, archive_path_issue=archive_path_issue)


def preflight_frame(frame: pd.DataFrame) -> dict[str, Any]:
    if frame.empty or len(frame.columns) == 0:
        raise ValueError("資料表沒有資料或欄位。")
    normalized = [normalize_header(x) for x in frame.columns]
    if len(set(normalized)) != len(normalized):
        raise ValueError("欄位名稱正規化後重複，請先建立明確 mapping。")
    mapped = _column_mapping(normalized)
    wide_variables = [VARIABLE_ALIASES[key] for key in normalized if key in VARIABLE_ALIASES]
    if "observed_at" not in mapped:
        raise ValueError("缺少觀測時間欄位；需提供 observed_at/timestamp/datetime。")
    if not wide_variables and not {"variable_code", "value", "unit"}.issubset(mapped):
        raise ValueError("請提供長表 variable_code/value/unit，或至少一個已知寬表量測欄位。")
    return {
        "rows": int(len(frame)),
        "columns": int(len(frame.columns)),
        "column_names": [str(x) for x in frame.columns],
        "normalized_columns": normalized,
        "mapping_mode": "wide" if wide_variables else "long",
        "recognized_variables": sorted(set(wide_variables)),
        "missing_cells": int(frame.replace("", np.nan).isna().sum().sum()),
        "duplicate_source_rows": int(frame.duplicated().sum()),
        "source_values_are_strings": True,
        "warnings": [
            "原始檔案只讀保存；缺值不補零。",
            "正式研究資格仍需研究者依資料權利、SOP、方法與時間資格審查。",
        ],
    }


def standardize_frame(
    frame: pd.DataFrame,
    *,
    content_sha256: str,
    project_id: str,
    farm_id: str | None,
    pond_id: str | None,
    cycle_id: str | None,
    study_id: str | None,
    source_type: str,
    mapping_version: str,
    device_id_default: str | None = None,
    received_at: str | None = None,
) -> list[dict[str, Any]]:
    normalized = [normalize_header(x) for x in frame.columns]
    frame = frame.copy()
    frame.columns = normalized
    mapping = _column_mapping(normalized)
    wide = [key for key in normalized if key in VARIABLE_ALIASES]
    out: list[dict[str, Any]] = []
    source_id = f"file:{content_sha256}"
    received_at = received_at or now_iso()
    for idx, raw in frame.iterrows():
        row_no = int(idx) + 2
        observed_raw = _get(raw, mapping, "observed_at")
        device_id = _get(raw, mapping, "device_id") or device_id_default or f"FILE-{content_sha256[:12]}"
        event_id = _get(raw, mapping, "event_id") or f"FILE-{content_sha256[:12]}-ROW-{row_no}"
        sequence_raw = _get(raw, mapping, "sequence_no")
        try:
            sequence_no = int(sequence_raw) if sequence_raw != "" else None
        except (TypeError, ValueError):
            sequence_no = None
        if wide:
            measurements = [
                {"channel_id": f"FILE-{VARIABLE_ALIASES[key].upper()}-{content_sha256[:8]}", "variable_code": VARIABLE_ALIASES[key], "value": raw.get(key, ""), "unit": _infer_wide_unit(key)}
                for key in wide
                if str(raw.get(key, "")).strip() != ""
            ]
            # A wide row with all measurement cells empty remains in the audit trail.
            if not measurements:
                measurements = [{"channel_id": "FILE-MISSING", "variable_code": "unknown", "value": "", "unit": "unknown"}]
        else:
            measurements = [{
                "channel_id": _get(raw, mapping, "channel_id") or f"FILE-ROW-{row_no}",
                "variable_code": _get(raw, mapping, "variable_code"),
                "value": _get(raw, mapping, "value"),
                "unit": _get(raw, mapping, "unit"),
            }]
        for measurement in measurements:
            record = _normalize_record(
                measurement=measurement,
                observed_raw=observed_raw,
                project_id=project_id,
                farm_id=farm_id or _get(raw, mapping, "farm_id"),
                pond_id=pond_id or _get(raw, mapping, "pond_id"),
                cycle_id=cycle_id or _get(raw, mapping, "cycle_id"),
                study_id=study_id,
                source_id=source_id,
                source_type=source_type,
                artifact_id=None,
                import_id=None,
                device_id=device_id,
                event_id=event_id,
                sequence_no=sequence_no,
                source_row_no=row_no,
                mapping_version=mapping_version,
                received_at=received_at,
                raw_payload={str(k): (None if str(v) == "" else str(v)) for k, v in raw.to_dict().items()},
            )
            out.append(record)
    return out


def normalize_iot_event(
    event: IoTEvent,
    *,
    project_id: str,
    farm_id: str,
    pond_id: str,
    cycle_id: str | None,
    calibration_version: str,
    source_id: str,
    received_at: str | None = None,
) -> list[dict[str, Any]]:
    received_at = received_at or now_iso()
    return [
        _normalize_record(
            measurement=m.model_dump(), observed_raw=event.observed_at,
            project_id=project_id, farm_id=farm_id, pond_id=pond_id, cycle_id=cycle_id,
            study_id=None, source_id=source_id, source_type="iot",
            artifact_id=None, import_id=None, device_id=event.device_id, event_id=event.event_id,
            sequence_no=event.sequence_no, source_row_no=None, mapping_version=event.schema_version,
            received_at=received_at, calibration_version=calibration_version,
            raw_payload=event.model_dump(mode="json"),
        )
        for m in event.measurements
    ]


def _normalize_record(*, measurement: dict[str, Any], observed_raw: Any, project_id: str, farm_id: str | None,
                      pond_id: str | None, cycle_id: str | None, study_id: str | None, source_id: str,
                      source_type: str, artifact_id: str | None, import_id: str | None, device_id: str,
                      event_id: str, sequence_no: int | None, source_row_no: int | None,
                      mapping_version: str, received_at: str, raw_payload: dict[str, Any],
                      calibration_version: str = "UNVERIFIED") -> dict[str, Any]:
    reasons: list[str] = []
    status = "PASS"
    observed_at_raw = str(observed_raw or "").strip()
    utc_value: str | None = None
    offset_minutes: int | None = None
    try:
        if not re.search(r"(?:Z|[+-]\d{2}:?\d{2})$", observed_at_raw):
            raise ValueError("missing_timezone")
        stamp = pd.Timestamp(observed_at_raw)
        if stamp.tzinfo is None:
            raise ValueError("missing_timezone")
        utc = stamp.tz_convert("UTC")
        utc_value = utc.isoformat()
        offset_minutes = int(stamp.utcoffset().total_seconds() / 60) if stamp.utcoffset() else 0
    except Exception as exc:
        reasons.append("INVALID_OR_TIMEZONE_MISSING")
        status = "REJECT"
    variable = normalize_header(measurement.get("variable_code", ""))
    variable = VARIABLE_ALIASES.get(variable, variable)
    unit_raw = str(measurement.get("unit", "")).strip()
    unit_key = unit_raw.casefold().replace("μ", "u")
    value_raw = measurement.get("value", "")
    value: float | None = None
    canonical_unit = unit_raw or "unknown"
    if variable not in UNIT_ALIASES:
        reasons.append("UNKNOWN_VARIABLE")
        status = "REJECT"
    else:
        unit_info = UNIT_ALIASES[variable].get(unit_key)
        if unit_info is None:
            reasons.append("UNKNOWN_UNIT")
            status = "REJECT"
        else:
            canonical_unit, factor = unit_info
            if str(value_raw).strip() == "":
                reasons.append("MISSING_VALUE")
                status = "REVIEW" if status != "REJECT" else status
            else:
                try:
                    value = float(value_raw) * factor
                    if not np.isfinite(value):
                        raise ValueError("non_finite")
                except (TypeError, ValueError):
                    reasons.append("INVALID_NUMERIC_VALUE")
                    status = "REJECT"
    if farm_id is None or pond_id is None:
        reasons.append("SCOPE_INCOMPLETE")
        status = "REVIEW" if status != "REJECT" else status
    if utc_value is None:
        utc_value = ""
    canonical_payload = {
        "project_id": project_id, "device_id": device_id, "event_id": event_id,
        "channel_id": str(measurement.get("channel_id") or ""), "variable_code": variable,
        "value": value, "unit": canonical_unit, "observed_at_utc": utc_value,
    }
    content_hash = hashlib.sha256(json.dumps(canonical_payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    dedupe_key = hashlib.sha256(f"{project_id}|{device_id}|{event_id}|{canonical_payload['channel_id']}".encode()).hexdigest()
    return {
        **canonical_payload,
        "farm_id": farm_id, "pond_id": pond_id, "cycle_id": cycle_id, "study_id": study_id,
        "source_id": source_id, "source_type": source_type, "artifact_id": artifact_id,
        "import_id": import_id, "sequence_no": sequence_no, "observed_at_raw": observed_at_raw,
        "offset_minutes": offset_minutes, "received_at": received_at, "available_at": received_at,
        "qc_status": status, "qc_reasons": reasons, "source_row_no": source_row_no,
        "calibration_version": calibration_version, "mapping_version": mapping_version,
        "raw_payload": raw_payload, "content_hash": content_hash, "dedupe_key": dedupe_key,
    }


def persist_records(session: Session, records: list[dict[str, Any]], *, import_id: str | None = None) -> dict[str, int]:
    counts = {"accepted": 0, "review": 0, "rejected": 0, "duplicate": 0, "conflict": 0}
    for record in records:
        record["import_id"] = import_id or record.get("import_id")
        existing = session.scalar(select(Observation).where(Observation.dedupe_key == record["dedupe_key"]))
        if existing is not None:
            if existing.content_hash == record["content_hash"]:
                counts["duplicate"] += 1
                continue
            counts["conflict"] += 1
            session.add(QCFlag(
                id=new_id("qcf"), project_id=record["project_id"], import_id=import_id,
                observation_id=existing.id, code="CONFLICTING_REPLAY", severity="CRITICAL",
                message="同一 device_id + event_id + channel_id 出現不同內容；保留既有值，未覆寫。",
                created_at=now_iso(),
            ))
            continue
        observation = Observation(id=new_id("obs"), **record)
        session.add(observation)
        if observation.qc_status == "PASS":
            counts["accepted"] += 1
        elif observation.qc_status == "REVIEW":
            counts["review"] += 1
        else:
            counts["rejected"] += 1
        for reason in observation.qc_reasons:
            session.add(QCFlag(
                id=new_id("qcf"), project_id=observation.project_id, import_id=import_id,
                observation_id=observation.id, code=reason,
                severity="CRITICAL" if observation.qc_status == "REJECT" else "WARNING",
                message=f"資料收件品質狀態：{reason}；未將缺值補為零。", created_at=now_iso(),
            ))
    return counts


def build_import_status(counts: dict[str, int]) -> str:
    if counts["rejected"] and not (counts["accepted"] or counts["review"]):
        return "QC_REJECT"
    if counts["review"] or counts["rejected"] or counts["conflict"]:
        return "QC_REVIEW"
    return "QC_PASS"


def _column_mapping(columns: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for canonical, aliases in FIELD_ALIASES.items():
        for column in columns:
            if column in aliases:
                result[canonical] = column
                break
    return result


def _get(row: pd.Series, mapping: dict[str, str], key: str) -> str:
    column = mapping.get(key)
    return str(row.get(column, "")).strip() if column else ""


def _infer_wide_unit(column: str) -> str:
    token = normalize_header(column)
    if token.endswith("_g_kg") or token.endswith("_ppt"):
        return "g/kg" if token.endswith("_g_kg") else "ppt"
    if "mg_l" in token:
        return "mg/L"
    return DEFAULT_UNIT[VARIABLE_ALIASES[token]]

