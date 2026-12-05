from __future__ import annotations

import csv
import io
import json
from typing import Any, Iterable


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return str(value)


def _rows(job: Any, result: dict[str, Any], review: dict[str, Any] | None) -> Iterable[list[str]]:
    report = result.get("report", {}) or {}
    verification = result.get("verification", {}) or {}
    yield ["section", "field", "value", "source"]
    metadata = [
        ("provenance", "job_id", job.id, "analysis_jobs"),
        ("provenance", "snapshot_id", job.snapshot_id, "analysis_jobs"),
        ("provenance", "revision_no", getattr(job, "revision_no", 1), "analysis_jobs"),
        ("provenance", "revision_of_job_id", getattr(job, "revision_of_job_id", None), "analysis_jobs"),
        ("provenance", "revision_note", getattr(job, "revision_note", None), "analysis_jobs"),
        ("provenance", "artifact_root", result.get("artifact_root"), "verified research output"),
        ("provenance", "origin", result.get("origin"), "verified research output"),
        ("provenance", "release_state", "LOCKED", "release policy"),
        ("sample", "field_windows", report.get("field_windows"), "report.json"),
        ("sample", "lab_development_tanks", report.get("lab_development_tanks"), "report.json"),
        ("sample", "lab_validation_tanks", report.get("lab_validation_tanks"), "report.json"),
        ("method", "engine_entrypoint", result.get("engine_entrypoint"), "verified research output"),
        ("method", "model_comparisons", report.get("model_comparisons"), "report.json"),
        ("verification", "database_integrity", verification.get("database_integrity"), "verify_outputs.py"),
        ("verification", "checked_output_files", verification.get("checked_output_files"), "verify_outputs.py"),
        ("limitation", "scientific_release", result.get("scientific_release"), "release policy"),
        ("limitation", "prediction_release", result.get("prediction_release"), "release policy"),
        ("limitation", "statement", "Synthetic data only; PI review and lawful release are still required.", "release policy"),
    ]
    if review:
        metadata.extend([
            ("review", "decision", review.get("decision"), "review_decisions"),
            ("review", "reviewer_role", review.get("reviewer_role"), "review_decisions"),
            ("review", "created_at", review.get("created_at"), "review_decisions"),
        ])
    for section, field, value, source in metadata:
        yield [section, field, _text(value), source]
    for row in result.get("metrics", []) or []:
        for field in ("cohort", "partition", "tier", "n", "events", "brier", "auc", "ap", "log_loss", "origin"):
            yield ["metric", field, _text(row.get(field)), "metrics.csv / Plotly figure"]


def build_csv(job: Any, result: dict[str, Any], review: dict[str, Any] | None = None) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerows(_rows(job, result, review))
    return output.getvalue().encode("utf-8-sig")


def _pdf_escape(value: str) -> str:
    safe = value.encode("ascii", "replace").decode("ascii")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf(job: Any, result: dict[str, Any], review: dict[str, Any] | None = None) -> bytes:
    lines = [
        "AQUA RESEARCH PLATFORM - RESEARCH DRAFT",
        "Status: SYNTHETIC_ONLY / RELEASE LOCKED",
        f"Job: {job.id}",
        f"Snapshot: {job.snapshot_id}",
        f"Revision: {getattr(job, 'revision_no', 1)} / parent {getattr(job, 'revision_of_job_id', None) or '-'}",
        f"Source: {result.get('source', 'verified research output / metrics.csv')}",
        "",
        "SAMPLE",
        f"Field windows: {result.get('report', {}).get('field_windows', '-')}",
        f"Lab validation tanks: {result.get('report', {}).get('lab_validation_tanks', '-')}",
        "",
        "METHOD",
        f"Engine: {result.get('engine_entrypoint', '-')}",
        f"Model comparisons: {result.get('report', {}).get('model_comparisons', '-')}",
        "",
        "RESULTS - SAME METRICS AS PLOTLY FIGURE",
    ]
    for row in (result.get("metrics", []) or [])[:18]:
        lines.append(f"{row.get('cohort','-')} | {row.get('partition','-')} | {row.get('tier','-')} | Brier {row.get('brier','-')} | AUC {row.get('auc','-')}")
    lines.extend([
        "",
        "LIMITATIONS",
        "Synthetic data only. This draft is not a published scientific result.",
        "PI review and lawful release are required before any visible result.",
        f"PI review: {review.get('decision') if review else 'PENDING'}",
        "",
        "Verification: output files and provenance remain in the controlled artifact store.",
    ])
    content = ["BT", "/F1 9 Tf", "50 760 Td"]
    for line in lines[:48]:
        content.extend([f"({_pdf_escape(line)}) Tj", "0 -14 Td"])
    content.append("ET")
    stream = "\n".join(content).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode("ascii"))
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return bytes(pdf)
