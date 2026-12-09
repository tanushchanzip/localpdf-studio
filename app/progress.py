"""Thread-safe in-memory progress tracker for long-running PDF and OCR jobs."""

from __future__ import annotations

import threading
import time
from typing import Any

_LOCK = threading.Lock()
_JOBS: dict[str, dict[str, Any]] = {}


def set_progress(
    job_id: str | None,
    current: int,
    total: int,
    message: str,
    phase: str = "processing",
    done: bool = False,
) -> None:
    """Update progress state for a job ID."""
    if not job_id:
        return

    safe_total = max(1, int(total))
    safe_current = max(0, min(safe_total, int(current)))
    percent = 100 if done else int(round((safe_current / safe_total) * 100))

    with _LOCK:
        _JOBS[job_id] = {
            "job_id": job_id,
            "current": safe_current,
            "total": safe_total,
            "percent": percent,
            "message": message,
            "phase": phase,
            "done": done,
            "updated_at": time.monotonic(),
        }
        # Prune stale entries older than 10 minutes
        now = time.monotonic()
        stale = [k for k, v in _JOBS.items() if now - v["updated_at"] > 600]
        for k in stale:
            _JOBS.pop(k, None)


def get_progress(job_id: str) -> dict[str, Any]:
    """Return latest progress state for a job ID."""
    with _LOCK:
        entry = _JOBS.get(job_id)
        if entry is not None:
            return dict(entry)
    return {
        "job_id": job_id,
        "current": 0,
        "total": 1,
        "percent": 0,
        "message": "Starting...",
        "phase": "waiting",
        "done": False,
    }


def clear_progress(job_id: str | None) -> None:
    """Remove a finished job entry."""
    if not job_id:
        return
    with _LOCK:
        _JOBS.pop(job_id, None)
