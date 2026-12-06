"""Run one bounded P35 dead-letter reconciliation pass."""

from __future__ import annotations

import argparse
import json

from backend.p1.db import SessionLocal, init_schema, set_session_context
from backend.p35_reconciliation import reconcile_failed_jobs


def main() -> int:
    parser = argparse.ArgumentParser(description="Reconcile failed synthetic research jobs without rerunning research.")
    parser.add_argument("--project-id", default=None)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--actor-id", default="p35-reconciler")
    args = parser.parse_args()
    init_schema()
    with SessionLocal() as session:
        set_session_context(session, args.project_id or "*", worker=True)
        result = reconcile_failed_jobs(
            session,
            project_id=args.project_id,
            limit=max(1, min(args.limit, 500)),
            actor_id=args.actor_id,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
