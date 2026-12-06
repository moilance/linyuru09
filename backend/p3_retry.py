"""Retry policy primitives shared by the worker and Celery task boundary."""

from __future__ import annotations

from typing import Any


class WorkerRetryableError(RuntimeError):
    """A transient worker failure that may be retried without changing inputs."""


DEFAULT_MAX_WORKER_RETRIES = 3


def worker_retry_limit(parameters: dict[str, Any] | None) -> int:
    """Return a bounded retry limit from job parameters, defaulting safely."""
    raw = (parameters or {}).get("max_worker_retries", DEFAULT_MAX_WORKER_RETRIES)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = DEFAULT_MAX_WORKER_RETRIES
    return max(0, min(value, 5))


def worker_retry_delay(retry_no: int) -> int:
    """Exponential backoff in seconds with a bounded upper limit."""
    return min(300, 2 ** max(0, int(retry_no)))
