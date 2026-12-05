from __future__ import annotations

import argparse
import json
import time

from backend.p1.config import settings
from backend.p1.db import SessionLocal, init_schema, set_session_context
from backend.p3_runtime import watchdog_once


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the P3 stale-job watchdog.")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=30)
    parser.add_argument("--timeout", type=int, default=settings.watchdog_timeout_seconds)
    args = parser.parse_args()
    init_schema()
    while True:
        with SessionLocal() as session:
            set_session_context(session, "*", worker=True)
            result = watchdog_once(session, timeout_seconds=args.timeout)
        print(json.dumps(result, ensure_ascii=False, default=str), flush=True)
        if args.once:
            return 0
        time.sleep(max(1, min(args.interval, 60)))


if __name__ == "__main__":
    raise SystemExit(main())
