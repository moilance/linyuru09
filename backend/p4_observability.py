"""Low-cardinality Prometheus metrics and safe request logging for P4."""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any

try:
    from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

    METRICS_AVAILABLE = True
    HTTP_REQUESTS = Counter("aqua_http_requests_total", "HTTP requests", ["method", "route", "status"])
    HTTP_LATENCY = Histogram("aqua_http_request_duration_seconds", "HTTP request latency", ["method", "route"])
    WORKER_EVENTS = Counter("aqua_worker_events_total", "Background worker lifecycle events", ["event"])
    OPEN_DEAD_LETTERS = Gauge("aqua_open_dead_letters", "Open background-job dead letters")
    OUTBOX_BACKLOG = Gauge("aqua_outbox_backlog", "Pending or dispatching outbox entries")
    RELEASE_LOCK = Gauge("aqua_scientific_release_lock", "1 while scientific release is locked")
    RELEASE_LOCK.set(1)
except ImportError:  # pragma: no cover - dependency audit path
    METRICS_AVAILABLE = False
    CONTENT_TYPE_LATEST = "text/plain; version=0.0.4"
    HTTP_REQUESTS = HTTP_LATENCY = WORKER_EVENTS = OPEN_DEAD_LETTERS = OUTBOX_BACKLOG = RELEASE_LOCK = None  # type: ignore[assignment]

    def generate_latest() -> bytes:
        return b"# prometheus-client is not installed\n"


logger = logging.getLogger("aqua-research.p4")


def route_template(request: Any) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", request.url.path)


def observe_request(request: Any, response: Any, started: float, request_id: str) -> None:
    route = route_template(request)
    status = str(response.status_code)
    if METRICS_AVAILABLE:
        HTTP_REQUESTS.labels(request.method, route, status).inc()
        HTTP_LATENCY.labels(request.method, route).observe(time.perf_counter() - started)
    logger.info(
        json.dumps(
            {
                "event": "http_request",
                "request_id": request_id,
                "method": request.method,
                "route": route,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
            ensure_ascii=False,
        )
    )


def observe_worker_event(event: str) -> None:
    """Record a bounded-cardinality worker event without exposing project data."""
    if METRICS_AVAILABLE:
        WORKER_EVENTS.labels(event).inc()


def refresh_job_health_metrics(session: Any) -> None:
    """Refresh aggregate job gauges from the database for scrape visibility."""
    if not METRICS_AVAILABLE:
        return
    from sqlalchemy import func, select

    from .p1.db import JobDeadLetter, JobOutbox

    open_dead_letters = session.scalar(
        select(func.count()).select_from(JobDeadLetter).where(JobDeadLetter.status == "OPEN")
    ) or 0
    outbox_backlog = session.scalar(
        select(func.count()).select_from(JobOutbox).where(JobOutbox.status.in_(["PENDING", "DISPATCHING"]))
    ) or 0
    OPEN_DEAD_LETTERS.set(int(open_dead_letters))
    OUTBOX_BACKLOG.set(int(outbox_backlog))


def new_request_id() -> str:
    return uuid.uuid4().hex
