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


@router.post("/spots")
async def add_spot(body: dict):
    iata = (body.get("iata") or "").strip().upper()
    name = (body.get("name") or "").strip()
    try:
        lat, lon = float(body.get("lat")), float(body.get("lon"))
    except (TypeError, ValueError):
        raise HTTPException(400, "需要有效的经纬度") from None
    if not iata or not name:
        raise HTTPException(400, "机场与机位名称必填")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(400, "经纬度超出范围")
    spot = db.spot_add(iata, name[:60], lat, lon,
                       runway=(body.get("runway") or "")[:20],
                       side=(body.get("side") or "")[:20],
                       notes=(body.get("notes") or "")[:300],
                       best_time=(body.get("best_time") or "")[:60])
    return {"ok": True, "spot": spot}


@router.delete("/spots/{spot_id}")
async def delete_spot(spot_id: int):
    if not db.spot_delete(spot_id):
        raise HTTPException(404, "机位不存在")
    return {"ok": True}
