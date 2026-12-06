"""Runway / spotting-spot endpoints."""
from __future__ import annotations

import datetime as dt
import time

from fastapi import APIRouter, HTTPException, Query

from .. import db, net
from ..data import airports_repo
from ..services import runways

router = APIRouter(tags=["runways"])


def _airport(code: str) -> dict:
    ap = airports_repo.resolve(code)
    if not ap:
        hits = airports_repo.search(code, limit=1)
        ap = airports_repo.resolve(hits[0]["iata"] or hits[0]["icao"]) if hits else None
    if not ap:
        raise HTTPException(404, f"找不到机场 {code}")
    return airports_repo.public(ap)


@router.get("/airport/{code}/runways")
async def airport_runways(
    code: str,
    at: str = Query("", description="ISO 时间，默认当前"),
    refresh: bool = False,
):
    info = _airport(code)
    ts = time.time()
    if at:
        try:
            ts = dt.datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp()
        except ValueError:
            raise HTTPException(400, "at 需要 ISO 时间，例如 2026-12-03T07:30:00+08:00") from None
    net.set_context(f"跑道 {info['iata'] or info['icao']}")
    return await runways.airport_board(info, at=ts, refresh=refresh)
