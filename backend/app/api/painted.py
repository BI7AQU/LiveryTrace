"""Painted-aircraft catalogue endpoint (layout source: user-supplied gallery)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..services import painted, painted_crawl, painted_import

router = APIRouter(tags=["catalog"])


@router.get("/painted")
async def list_painted(q: str = "", airline: str = "", limit: int = 0):
    data = painted.load()
    items = data["items"]
    if q:
        needle = q.strip().upper()
        items = [
            i for i in items
            if needle in (i["reg"] or "").upper()
            or needle in (i["name"] or "").upper()
            or needle in (i["paint_name"] or "").upper()
            or needle in (i["airline"] or "").upper()
        ]
    if airline:
        items = [i for i in items if i["airline"] == airline]
    if limit > 0:
        items = items[:limit]
    return {**data, "items": items, "count": len(items)}


@router.get("/painted/status")
async def painted_status():
    data = painted.load()
    return {
        "count": data["count"],
        "coverage": data["coverage"],
        "snapshot": data["snapshot"],
        "cache": data["cache"],
        "note": data["note"],
        "template": painted.snapshot_template(),
    }


@router.post("/painted/refresh")
async def painted_refresh():
    """Crawl cmcp.variflight.com and merge the result into the local cache."""
    try:
        result = await painted_crawl.crawl()
    except Exception as exc:  # noqa: BLE001 - surface the reason, never fake data
        raise HTTPException(502, f"抓取失败：{exc}") from None
    painted.load(force=True)
    data = painted.load()
    diff = result.get("diff") or {}
    return {
        "ok": True,
        "count": result["count"],
        "fetched_at": result["fetched_at"],
        "source": result["source"],
        "source_kind": result["source_kind"],
        "diff": {
            "added": diff.get("added") or [],
            "removed": diff.get("removed") or [],
            "renamed": diff.get("renamed") or [],
            "reimaged": diff.get("reimaged") or [],
            "unchanged": diff.get("unchanged") or 0,
        },
        "note": result.get("note") or "",
        "catalog": {
            "count": data["count"],
            "coverage": data["coverage"],
            "cache": data["cache"],
        },
    }


@router.post("/painted/import-to-liveries")
async def painted_to_registry(dry_run: bool = False):
    """Write the crawled catalogue into the local livery registry."""
    try:
        if dry_run:
            return painted_import.plan()
        result = painted_import.import_all()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    painted.load(force=True)
    return result
