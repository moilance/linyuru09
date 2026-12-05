from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from .config import settings


ALLOWED_SUFFIXES = {".csv", ".xlsx"}


def safe_filename(name: str) -> str:
    name = Path(name or "upload.csv").name
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)
    return name[:180] or "upload.csv"


def save_artifact(content: bytes, filename: str) -> tuple[str, Path, str]:
    digest = hashlib.sha256(content).hexdigest()
    object_id = uuid.uuid4().hex
    suffix = Path(safe_filename(filename)).suffix.lower()
    path = settings.upload_dir / f"{object_id}{suffix}"
    path.write_bytes(content)
    return object_id, path, digest

