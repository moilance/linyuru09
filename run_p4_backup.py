"""Create and verify a PostgreSQL custom-format backup without logging secrets."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.engine import make_url

from backend.p1.config import settings


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def create_backup(output_dir: Path, *, pg_dump_bin: str = "pg_dump") -> dict[str, object]:
    if not settings.database_url.startswith("postgresql"):
        raise RuntimeError("P4 backup requires PostgreSQL; SQLite fallback is not a production backup.")
    if settings.backup_encryption_required:
        raise RuntimeError("P4_BACKUP_ENCRYPTION_REQUIRED=true: configure encrypted object-storage/KMS export before production use.")
    url = make_url(settings.database_url)
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = _timestamp()
    dump_path = output_dir / f"aqua_research_{stamp}.dump"
    manifest_path = output_dir / f"aqua_research_{stamp}.manifest.json"
    command = [
        pg_dump_bin,
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--file",
        str(dump_path),
        "--host",
        url.host or "127.0.0.1",
        "--port",
        str(url.port or 5432),
        "--username",
        url.username or "",
        "--dbname",
        url.database or "",
    ]
    environment = os.environ.copy()
    if url.password:
        environment["PGPASSWORD"] = url.password
    result = subprocess.run(command, env=environment, capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        if dump_path.exists():
            dump_path.unlink()
        raise RuntimeError("pg_dump failed; database backup was not retained.")
    if not dump_path.is_file() or dump_path.stat().st_size == 0:
        raise RuntimeError("pg_dump returned success but produced no backup file.")
    pg_restore = shutil.which("pg_restore")
    restore_check = "not_available"
    if pg_restore:
        listed = subprocess.run([pg_restore, "--list", str(dump_path)], capture_output=True, text=True, timeout=60)
        if listed.returncode != 0:
            raise RuntimeError("pg_restore --list failed; backup integrity check failed.")
        restore_check = "passed"
    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "format": "postgresql-custom",
        "file": dump_path.name,
        "bytes": dump_path.stat().st_size,
        "sha256": _sha256(dump_path),
        "database_host": url.host,
        "database_name": url.database,
        "restore_list_check": restore_check,
        "scientific_release_locked": True,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a P4 PostgreSQL backup.")
    parser.add_argument("--output-dir", default=str(settings.backup_dir))
    parser.add_argument("--pg-dump-bin", default=os.getenv("P4_PG_DUMP_BIN", "pg_dump"))
    args = parser.parse_args()
    result = create_backup(Path(args.output_dir), pg_dump_bin=args.pg_dump_bin)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
