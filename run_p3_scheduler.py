from __future__ import annotations

import argparse
import json
import socket
import time

from backend.p1.db import SessionLocal, init_schema, set_session_context
from backend.p1.config import settings
from backend.p3_runtime import scheduler_once


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the single-leader P3 outbox scheduler.")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--holder-id", default=f"scheduler:{socket.gethostname()}")
    parser.add_argument("--interval", type=int, default=10)
    parser.add_argument("--force", action="store_true", help="允許在 P3_SCHEDULER_ENABLED=false 時做一次驗證")
    args = parser.parse_args()
    init_schema()
    while True:
        with SessionLocal() as session:
            set_session_context(session, "*", worker=True)
            result = scheduler_once(session, holder_id=args.holder_id, force=args.force)
        print(json.dumps(result, ensure_ascii=False, default=str), flush=True)
        if args.once:
            return 0
        time.sleep(max(1, min(args.interval, 60)))


if __name__ == "__main__":
    raise SystemExit(main())
