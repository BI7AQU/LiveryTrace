from __future__ import annotations

import datetime as dt
import time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query

from .. import config, db, net
from ..data import airlines
from ..data import airports_repo
from ..errors import ProviderError
from ..services import predict, schedule

router = APIRouter(tags=["board"])


def _local_today(tz_name: str) -> dt.date:
    try:
        return dt.datetime.now(ZoneInfo(tz_name)).date()
    except Exception:  # noqa: BLE001
        return dt.date.today()


@router.get("/board")
async def board(
    airport: str = Query(..., description="IATA / ICAO / 城市名"),
    date: str = "",
    direction: str = Query("both", pattern="^(both|arr|dep)$"),
    only_special: bool = False,
    refresh: bool = False,
):
    ap = airports_repo.resolve(airport)
    if not ap:
        hits = airports_repo.search(airport, limit=1)
        if not hits:
            raise HTTPException(404, f"找不到机场 {airport}")
        ap = airports_repo.resolve(hits[0]["iata"] or hits[0]["icao"]) or ap
    info = airports_repo.public(ap)
    iata = info["iata"] or info["icao"]
    tz = info["timezone"]

    if date:
        try:
            day = dt.date.fromisoformat(date)
        except ValueError:
            raise HTTPException(400, "日期格式应为 YYYY-MM-DD") from None
    else:
        day = _local_today(tz)

    net.set_context(f"看板 {iata} {day.isoformat()}")
    # 版本前缀：结构调整后旧缓存自动失效（2.3.0 起航班带 airline_iata/icao）
    cache_key = f"board:v3:{iata}:{day.isoformat()}:{direction}"
    if not refresh:
        cached = db.cache_get(cache_key)
        if cached:
            cached["cached"] = True
            return cached

    try:
        rows, attempts = await schedule.fetch(iata, day)
    except ProviderError as exc:
        # upstream is down: serve yesterday's board instead of failing the page
        stale = db.cache_get(cache_key, max_age=24 * 3600)
        if stale:
            stale["cached"] = True
            stale["stale"] = True
            stale["stale_error"] = str(exc)
            return stale
        raise HTTPException(502, str(exc)) from None

    rows = schedule.filter_direction(rows, direction)
    scored = predict.build(rows)
    # 航司码用于「关注航司」匹配：IATA 两位 / ICAO 三位
    for f in scored:
        codes = airlines.parse_callsign(f.get("flight_no") or "")
        f["airline_iata"] = codes["airline_iata"]
        f["airline_icao"] = codes["airline_icao"]
        # 看板统一用两位 IATA 航班号（上游偶尔给 ICAO 三字码，如 CYZ263 → 8Y263）
        if codes["flight_iata"]:
            f["flight_no"] = codes["flight_iata"]
    total = len(scored)
    if only_special:
        scored = [f for f in scored if f["tier"] != "normal"]
    limit = int(config.load()["general"]["max_board"])
    scored = scored[:limit]

    payload = {
        "airport": info,
        "date": day.isoformat(),
        "direction": direction,
        "only_special": only_special,
        "timezone": tz,
        "sources": attempts,
        "stats": {
            "total": total,
            "returned": len(scored),
            "confirmed": sum(1 for f in scored if f["tier"] == "confirmed"),
            "likely": sum(1 for f in scored if f["tier"] == "likely"),
            "watch": sum(1 for f in scored if f["tier"] == "watch"),
        },
        "flights": scored,
        "generated_at": int(time.time()),
        "cached": False,
    }
    ttl = int(config.load()["general"]["board_ttl"])
    if day >= _local_today(tz):
        db.cache_set(cache_key, payload, ttl)
    return payload
