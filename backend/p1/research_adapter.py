"""Allow-listed seam to the preserved Python research engine.

The engine is not imported by P1 HTTP routes.  P2 workers may call this module
with a frozen, approved synthetic snapshot.  User-provided command strings,
paths, SQL and Python expressions are intentionally impossible inputs here.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ENGINE_ROOT = ROOT / "vendor" / "research_engine"
ALLOWED = {
    "fixture": ("integrated.py", "demo"),
    "demo": ("integrated.py", "demo"),
    "freeze": ("integrated.py", "freeze"),
    "run": ("integrated.py", "run"),
    "verify": ("verify_outputs.py",),
}


def build_command(mode: str, *, data_dir: str | None = None, approval: str | None = None, output_dir: str | None = None) -> list[str]:
    if mode not in ALLOWED:
        raise ValueError("研究引擎只允許 fixture/freeze/run/verify。")
    command = [sys.executable, *ALLOWED[mode]]
    if mode in {"fixture", "demo"}:
        command += ["--out", output_dir or "p2_fixture_output"]
    elif mode == "freeze":
        command += ["--data", data_dir or "", "--out", output_dir or ""]
    elif mode == "run":
        command += ["--data", data_dir or "", "--approval", approval or "", "--out", output_dir or ""]
    elif mode == "verify":
        command += [output_dir or ""]
    required_values = {
        "fixture": [output_dir or "p2_fixture_output"],
        "demo": [output_dir or "p2_demo_output"],
        "freeze": [data_dir, output_dir],
        "run": [data_dir, approval, output_dir],
        "verify": [output_dir],
    }[mode]
    if any(not value or str(value).startswith("-") for value in required_values):
        raise ValueError("研究引擎工作需要明確的受控資料與輸出路徑。")
    return command


def run_allowlisted(mode: str, **kwargs: str) -> subprocess.CompletedProcess[str]:
    command = build_command(mode, **kwargs)
    return subprocess.run(command, cwd=ENGINE_ROOT, shell=False, check=False, capture_output=True, text=True, timeout=3600)

