"""Live traffic near an airport, matched against the painted-aircraft catalogue."""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Query

from .. import db, net
from ..data import airlines, airports_repo
from ..errors import ProviderError
from ..providers import registry
from ..services import painted

router = APIRouter(tags=["adsb"])

SOURCE_LABEL = {"variflight_adsb": "飞常准 ADS-B", "adsb_lol": "adsb.lol（社区免密钥）"}


@router.get("/adsb/nearby")
async def nearby(
    airport: str = Query(..., description="IATA / ICAO"),
    radius_km: float = 100,
    refresh: bool = False,
):
    ap = airports_repo.resolve(airport)
    if not ap:
        hits = airports_repo.search(airport, limit=1)
        ap = airports_repo.resolve(hits[0]["iata"] or hits[0]["icao"]) if hits else None
    if not ap:
        raise HTTPException(404, f"找不到机场 {airport}")
    info = airports_repo.public(ap)
    iata = info["iata"] or info["icao"]
    radius_m = int(max(10, min(radius_km, 300)) * 1000)

    providers = [p for p in registry.for_capability("adsb") if p.configured()]
    if not providers:
        return {
            "configured": False,
            "airport": info,
            "radius_km": radius_m / 1000,
            "count": 0,
            "matched": 0,
            "aircraft": [],
            "note": "没有可用的实时空域数据源：adsb.lol 已关闭，飞常准 ADS-B 也缺 clientId / secretKey。",
        }

    cache_key = f"adsb:{iata}:{radius_m}"
    if not refresh:
        cached = db.cache_get(cache_key)
        if cached:
            cached["cached"] = True
            return cached

    net.set_context(f"空域 {iata} {int(radius_m / 1000)}km")
    rows: list[dict] = []
    used = providers[0].id
    errors: list[str] = []
    for provider in providers:
        try:
            rows = await provider.nearby(float(info["lat"]), float(info["lon"]), radius_m)
        except ProviderError as exc:
            errors.append(f"{SOURCE_LABEL.get(provider.id, provider.id)}：{exc}")
            continue
        used = provider.id
        if rows:
            break
    if not rows and errors and len(errors) == len(providers):
        return {
            "configured": True,
            "airport": info,
            "radius_km": radius_m / 1000,
            "count": 0,
            "matched": 0,
            "aircraft": [],
            "error": "；".join(errors),
            "note": "所有实时空域数据源都调用失败，请检查网络与密钥。",
        }

    catalogue = {painted.normalize(i["reg"]): i for i in painted.load()["items"]}
    regs = [r["reg"] for r in rows if r["reg"]]
    liveries = db.livery_map(regs)
    missing_flights = [r["flight_no"] for r in rows if not r["reg"] and r["flight_no"]]
    forecasts = db.predict_regs(missing_flights) if missing_flights else {}
    forecast_liveries = db.livery_map([f["reg"] for f in forecasts.values()])

    aircraft = []
    for row in rows:
        reg = row["reg"]
        match = None
        confidence = ""
        cat = catalogue.get(painted.normalize(reg)) if reg else None
        if cat:
            match = {"reg": reg, "paint_name": cat["paint_name"], "airline": cat["airline"],
                     "aircraft_type": cat["aircraft_type"], "image_url": cat["image_url"],
                     "source": "catalogue"}
            confidence = "confirmed"
        elif reg and reg in liveries:
            item = liveries[reg]
            match = {"reg": reg, "paint_name": item["livery"], "airline": item["airline"],
                     "aircraft_type": item["aircraft"], "image_url": "",
                     "source": "livery_db"}
            confidence = "confirmed"
        elif not reg and row["flight_no"] in forecasts:
            fc = forecasts[row["flight_no"]]
            cat = catalogue.get(painted.normalize(fc["reg"]))
            if cat:
                match = {"reg": fc["reg"], "paint_name": cat["paint_name"],
                         "airline": cat["airline"], "aircraft_type": cat["aircraft_type"],
                         "image_url": cat["image_url"], "source": "catalogue"}
            elif fc["reg"] in forecast_liveries:
                item = forecast_liveries[fc["reg"]]
                match = {"reg": fc["reg"], "paint_name": item["livery"],
                         "airline": item["airline"], "aircraft_type": item["aircraft"],
                         "image_url": "", "source": "livery_db"}
            if match:
                confidence = "predicted"
        codes = airlines.parse_callsign(row.get("flight_no") or "")
        aircraft.append({
            **row,
            "flight_icao": codes["flight_icao"],
            "flight_iata": codes["flight_iata"],
            "airline_icao": codes["airline_icao"],
            "airline_iata": codes["airline_iata"],
            "airline": codes["airline_name"],
            "match": match,
            "confidence": confidence,
        })

    matched = [a for a in aircraft if a["match"]]
    matched.sort(key=lambda a: (a["confidence"] != "confirmed", a["distance_km"]))
    payload = {
        "configured": True,
        "airport": info,
        "radius_km": radius_m / 1000,
        "count": len(aircraft),
        "matched": len(matched),
        "aircraft": aircraft,
        "matched_aircraft": matched,
        "generated_at": int(time.time()),
        "source": SOURCE_LABEL.get(used, used),
        "cached": False,
        "note": (
            f"位置与高度来自 {SOURCE_LABEL.get(used, used)}；注册号缺失时用本地航班号历史推断，"
            "会标注为「推测」。" if matched else
            (f"{SOURCE_LABEL.get(used, used)} 当前范围内没有收到任何飞机，"
             "不代表没有彩绘机。"
             if not aircraft else "当前范围内没有匹配到彩绘机。")
        ),
    }
    db.cache_set(cache_key, payload, 60)
    return payload
