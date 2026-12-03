from __future__ import annotations

from fastapi import APIRouter

from ..data import airports_repo

router = APIRouter(tags=["airports"])


@router.get("/airports/search")
async def search(q: str = "", limit: int = 12):
    return {"query": q, "results": airports_repo.search(q, limit=max(1, min(limit, 30)))}


@router.get("/airports/{code}")
async def detail(code: str):
    ap = airports_repo.resolve(code)
    return {"airport": airports_repo.public(ap) if ap else None}
