"""P37 synthetic species catalogue for product and contract validation.

These data are deliberately generated at the API boundary.  The React client
does not carry scientific values or pretend that a demo series is a research
result.  Each profile is a deterministic, labelled synthetic dataset that can
be inspected in the UI or downloaded as a CSV for the normal intake flow.
"""

from __future__ import annotations

import csv
import io
import math
from datetime import datetime, timedelta, timezone
from typing import Any

import plotly.graph_objects as go


_SPECIES: tuple[dict[str, Any], ...] = (
    {
        "id": "white-shrimp",
        "common_name": "白蝦",
        "scientific_name": "Litopenaeus vannamei",
        "group": "甲殼類",
        "culture_system": "室外池塘",
        "description": "以水溫、溶氧與鹽度觀察池塘環境的日內變化。",
        "accent": "mint",
        "primary_variable": "do",
        "variables": [
            {"code": "do", "label": "溶氧", "unit": "mg/L", "base": 5.4, "amplitude": 0.62},
            {"code": "temperature", "label": "水溫", "unit": "degC", "base": 27.4, "amplitude": 1.1},
            {"code": "salinity", "label": "鹽度", "unit": "g/kg", "base": 18.5, "amplitude": 0.8},
        ],
        "dataset": {"observations": 288, "qc_pass": 276, "batches": 6, "ponds": 3, "coverage_days": 12},
    },
    {
        "id": "hard-clam",
        "common_name": "文蛤",
        "scientific_name": "Meretrix lusoria",
        "group": "雙殼類",
        "culture_system": "潮間帶養殖區",
        "description": "以鹽度、濁度與水溫觀察潮汐環境與養殖區變化。",
        "accent": "sand",
        "primary_variable": "salinity",
        "variables": [
            {"code": "salinity", "label": "鹽度", "unit": "g/kg", "base": 24.8, "amplitude": 2.2},
            {"code": "temperature", "label": "水溫", "unit": "degC", "base": 25.1, "amplitude": 1.4},
            {"code": "turbidity", "label": "濁度", "unit": "NTU", "base": 11.8, "amplitude": 4.2},
        ],
        "dataset": {"observations": 240, "qc_pass": 231, "batches": 5, "ponds": 2, "coverage_days": 10},
    },
    {
        "id": "oyster",
        "common_name": "牡蠣",
        "scientific_name": "Crassostrea angulata",
        "group": "雙殼類",
        "culture_system": "沿岸吊養",
        "description": "以溶氧、鹽度與 pH 觀察吊養水層的日週期訊號。",
        "accent": "coral",
        "primary_variable": "ph",
        "variables": [
            {"code": "ph", "label": "pH", "unit": "pH", "base": 8.02, "amplitude": 0.16},
            {"code": "do", "label": "溶氧", "unit": "mg/L", "base": 6.8, "amplitude": 0.75},
            {"code": "salinity", "label": "鹽度", "unit": "g/kg", "base": 29.2, "amplitude": 1.6},
        ],
        "dataset": {"observations": 216, "qc_pass": 210, "batches": 4, "ponds": 4, "coverage_days": 9},
    },
    {
        "id": "large-algae",
        "common_name": "大型藻類",
        "scientific_name": "Gracilaria spp.",
        "group": "大型藻類",
        "culture_system": "近岸筏式",
        "description": "以水溫、光照與營養鹽觀察藻體生長環境的週期變化。",
        "accent": "teal",
        "primary_variable": "temperature",
        "variables": [
            {"code": "temperature", "label": "水溫", "unit": "degC", "base": 24.6, "amplitude": 1.8},
            {"code": "nitrate", "label": "硝酸鹽", "unit": "mg/L", "base": 0.42, "amplitude": 0.12},
            {"code": "salinity", "label": "鹽度", "unit": "g/kg", "base": 27.6, "amplitude": 1.1},
        ],
        "dataset": {"observations": 192, "qc_pass": 186, "batches": 4, "ponds": 2, "coverage_days": 8},
    },
)


def _profile(species: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in species.items() if key != "variables"}


def get_demo_species(species_id: str) -> dict[str, Any] | None:
    return next((species for species in _SPECIES if species["id"] == species_id), None)


def _rows(species: dict[str, Any], points: int | None = None) -> list[dict[str, Any]]:
    points = points or int(species["dataset"]["observations"] // len(species["variables"]))
    review_points = int((species["dataset"]["observations"] - species["dataset"]["qc_pass"]) // len(species["variables"]))
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows: list[dict[str, Any]] = []
    for index in range(points):
        observed_at = start + timedelta(hours=3 * index)
        for variable_index, variable in enumerate(species["variables"]):
            value = variable["base"] + variable["amplitude"] * math.sin(index / 3.3 + variable_index * 0.7)
            if variable["code"] == "ph":
                value = round(value, 3)
            else:
                value = round(value, 2)
            rows.append({
                "dataset_id": species["id"],
                "species": species["common_name"],
                "observed_at": observed_at.isoformat(),
                "variable_code": variable["code"],
                "value": value,
                "unit": variable["unit"],
                "qc_status": "REVIEW" if index < review_points else "PASS",
                "source_type": "synthetic_demo",
            })
    return rows


def _figure(species: dict[str, Any]) -> dict[str, Any]:
    rows = _rows(species)
    figure = go.Figure()
    for variable in species["variables"]:
        points = [row for row in rows if row["variable_code"] == variable["code"]]
        figure.add_trace(go.Scatter(
            x=[row["observed_at"] for row in points],
            y=[row["value"] for row in points],
            mode="lines+markers",
            name=f"{variable['label']} · {variable['unit']}",
            line={"width": 2},
            marker={"size": 5},
        ))
    figure.update_layout(
        height=320,
        margin={"l": 42, "r": 18, "t": 12, "b": 42},
        hovermode="x unified",
        legend={"orientation": "h", "y": 1.12, "x": 0, "font": {"size": 10}},
        xaxis={"title": "觀測時間", "showgrid": False},
        yaxis={"title": "量測值", "gridcolor": "#e2eee9"},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    return figure.to_plotly_json()


def species_payload(species: dict[str, Any]) -> dict[str, Any]:
    dataset = dict(species["dataset"])
    dataset["source"] = "synthetic species demo catalog"
    dataset["coverage_start"] = "2026-01-01T00:00:00+00:00"
    points = int(dataset["observations"] // len(species["variables"]))
    dataset["coverage_end"] = (datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(hours=3 * (points - 1))).isoformat()
    dataset["qc_rate"] = round(dataset["qc_pass"] / dataset["observations"], 4)
    return {
        **_profile(species),
        "variables": [{key: value for key, value in variable.items() if key not in {"base", "amplitude"}} for variable in species["variables"]],
        "dataset": dataset,
        "figure": _figure(species),
        "rows": len(_rows(species)),
        "origin": "SYNTHETIC_ONLY",
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
    }


def species_catalog(project_id: str) -> dict[str, Any]:
    return {
        "schema_version": "p37-synthetic-species-v1",
        "scope": project_id,
        "source": "synthetic species demo catalog",
        "origin": "SYNTHETIC_ONLY",
        "release_state": "LOCKED",
        "scientific_release": False,
        "prediction_release": False,
        "species": [species_payload(species) for species in _SPECIES],
    }


def species_csv(species_id: str) -> str:
    species = get_demo_species(species_id)
    if species is None:
        raise KeyError(species_id)
    output = io.StringIO()
    rows = _rows(species)
    writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()
