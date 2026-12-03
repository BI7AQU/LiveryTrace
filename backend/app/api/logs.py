"""Upstream API fetch log: what was called, how long it took, what came back."""
from __future__ import annotations

from fastapi import APIRouter

from .. import db

router = APIRouter(tags=["logs"])


@router.get("/logs")
async def list_logs(provider: str = "", only_error: bool = False, q: str = "",
                    limit: int = 100, offset: int = 0):
    data = db.api_logs(provider=provider, only_error=only_error, q=q,
                       limit=limit, offset=offset)
    return data


@router.get("/logs/stats")
async def log_stats():
    return db.api_log_stats()


@router.delete("/logs")
async def clear_logs():
    return {"ok": True, "cleared": db.api_log_clear()}
