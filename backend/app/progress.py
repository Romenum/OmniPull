from __future__ import annotations

import time
from typing import Any, Optional

_jobs: dict[str, dict[str, Any]] = {}
_JOB_TTL_SECONDS = 300.0


def _cleanup_old_jobs() -> None:
    now = time.time()
    expired = [
        jid for jid, info in _jobs.items() if now - info.get("updated_at", now) > _JOB_TTL_SECONDS
    ]
    for jid in expired:
        _jobs.pop(jid, None)


def create_job(
    job_id: Optional[str],
    *,
    total_items: int = 1,
    message: str = "Iniciando...",
) -> None:
    if not job_id:
        return
    _cleanup_old_jobs()
    now = time.time()
    _jobs[job_id] = {
        "job_id": job_id,
        "phase": "starting",  # starting | downloading | merging | zipping | done | error
        "percent": 0.0,
        "downloaded_bytes": 0,
        "total_bytes": None,
        "speed_bps": None,
        "current_item": 1 if total_items > 0 else 0,
        "total_items": max(1, total_items),
        "message": message,
        "started_at": now,
        "updated_at": now,
    }


def update_job(
    job_id: Optional[str],
    *,
    phase: Optional[str] = None,
    percent: Optional[float] = None,
    downloaded_bytes: Optional[int] = None,
    total_bytes: Optional[int] = None,
    speed_bps: Optional[float] = None,
    current_item: Optional[int] = None,
    total_items: Optional[int] = None,
    message: Optional[str] = None,
) -> None:
    if not job_id:
        return
    info = _jobs.get(job_id)
    if info is None:
        create_job(job_id, total_items=total_items or 1)
        info = _jobs[job_id]

    if phase is not None:
        info["phase"] = phase
    if downloaded_bytes is not None:
        info["downloaded_bytes"] = int(max(0, downloaded_bytes))
    if total_bytes is not None and total_bytes > 0:
        info["total_bytes"] = int(total_bytes)
    if speed_bps is not None:
        info["speed_bps"] = float(max(0.0, speed_bps))
    if current_item is not None:
        info["current_item"] = int(max(1, current_item))
    if total_items is not None:
        info["total_items"] = int(max(1, total_items))
    if message is not None:
        info["message"] = message

    if percent is not None:
        info["percent"] = round(min(100.0, max(0.0, float(percent))), 1)
    elif info.get("total_bytes"):
        ratio = info["downloaded_bytes"] / info["total_bytes"]
        info["percent"] = round(min(100.0, max(0.0, ratio * 100.0)), 1)

    info["updated_at"] = time.time()


def get_job(job_id: str) -> Optional[dict[str, Any]]:
    _cleanup_old_jobs()
    info = _jobs.get(job_id)
    return dict(info) if info else None


def finish_job(job_id: Optional[str], message: str = "Concluído!") -> None:
    update_job(job_id, phase="done", percent=100.0, message=message)


def fail_job(job_id: Optional[str], message: str = "Erro no download.") -> None:
    update_job(job_id, phase="error", message=message)
