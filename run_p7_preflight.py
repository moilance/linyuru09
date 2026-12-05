"""Run the P7 deployment preflight without exposing secret values."""

from __future__ import annotations

import argparse
import json
import os

from backend.p7_release_gate import evaluate_deployment_preflight


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate P7 deployment preflight checks.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output (default is also JSON for CI parsing).")
    args = parser.parse_args()
    del args
    result = evaluate_deployment_preflight(os.environ)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
