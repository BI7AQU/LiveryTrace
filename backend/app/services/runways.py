"""Runway geometry, active-runway advice and spotting positions.

Sources (both keyless):
  * OpenStreetMap / Overpass for runway centrelines, cached per airport for 30 d
  * Open-Meteo for current wind, cached 10 min

Given the runway heading and the wind, we pick the runway end with the largest
headwind component (aeroplanes land and take off into wind). Spotting positions
are then derived geometrically from each threshold:

  approach  on the extended centreline 1.6 km outside the threshold, looking in
  side      abeam the touchdown zone, ~450 m to one side of the centreline

They are marked as *geometric suggestions* in the UI: good for finding a place
to stand, not a substitute for airport security rules or local regulations.
"""
from __future__ import annotations

import datetime as dt
import math
import time
import time
from typing import Any
from urllib.parse import urlencode

from .. import config, db, net
from ..errors import ProviderError

R = 6371000.0
RUNWAY_TTL = 30 * 86400
WIND_TTL = 600


# ---------------------------------------------------------------- geo helpers
def _destination(lat: float, lon: float, bearing: float, distance_m: float) -> tuple[float, float]:
    br = math.radians(bearing)
    p1, l1 = math.radians(lat), math.radians(lon)
    dr = distance_m / R
    p2 = math.asin(math.sin(p1) * math.cos(dr) + math.cos(p1) * math.sin(dr) * math.cos(br))
    l2 = l1 + math.atan2(math.sin(br) * math.sin(dr) * math.cos(p1),
                         math.cos(dr) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180


def _bearing(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    dl = lon2 - lon1
    y = math.sin(dl) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def _distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * R * math.asin(min(1.0, math.sqrt(h)))


def _runway_name(bearing: float) -> str:
    num = int(round(bearing / 10.0)) % 36
    return f"{num or 36:02d}"


# ---------------------------------------------------------------- overpass
def _overpass_query(lat: float, lon: float) -> str:
    return (f'[out:json][timeout:{int(_cfg("timeout", 45))}];'
            f'way["aeroway"="runway"](around:10000,{lat:.5f},{lon:.5f});'
            f'out tags geom;')


def _cfg(key: str, default: Any = None) -> Any:
    return config.provider_cfg("runway_osm").get(key, default)


def _sources() -> list[str]:
    raw = [_cfg("base_url", "")] + str(_cfg("mirrors", "")).split(",")
    out: list[str] = []
    for item in raw:
        item = (item or "").strip()
        if item and item not in out:
            out.append(item)
    return out


async def fetch_runways(lat: float, lon: float, cache_key: str,
                        refresh: bool = False) -> tuple[list[dict], str]:
    """Return (runways, source) for the airport, using the local cache first."""
    if not refresh:
        cached = db.cache_get(f"runways:{cache_key}")
        if cached:
            return cached.get("runways") or [], "cache"

    query = _overpass_query(lat, lon)
    notes: list[str] = []
    # One dead mirror must not eat the whole budget: cap each attempt and stop
    # once the overall deadline is reached, then fall through to the next one.
    budget = float(_cfg("timeout", 45))
    deadline = time.monotonic() + budget
    for base in _sources():
        remaining = deadline - time.monotonic()
        if remaining < 3:
            notes.append("总超时，跳过剩余镜像")
            break
        url = base + ("&" if "?" in base else "?") + urlencode({"data": query})
        try:
            payload = await net.get_json(url, provider="runway_osm",
                                         timeout=min(remaining, 18.0), retries=1)
        except ProviderError as exc:
            notes.append(f"{base.split('/')[2]}: {exc}")
            continue
        runways = _parse(payload, lat, lon)
        if runways:
            db.cache_set(f"runways:{cache_key}", {"runways": runways,
                                                  "at": int(time.time())}, RUNWAY_TTL)
            return runways, base.split("/")[2]
        notes.append(f"{base.split('/')[2]}: 没有解析到跑道")
    raise ProviderError("runway_osm", "；".join(notes[-2:]) or "跑道数据获取失败")


def _parse(payload: dict, lat: float, lon: float) -> list[dict]:
    out: list[dict] = []
    for el in payload.get("elements") or []:
        tags = el.get("tags") or {}
        geom = el.get("geometry") or []
        pts = [(p["lat"], p["lon"]) for p in geom if "lat" in p]
        if len(pts) < 2:
            continue
        length = sum(_distance_m(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        if length < 700:
            continue
        if _distance_m((lat, lon), pts[0]) > 14000:
            continue
        heading = _bearing(pts[0], pts[-1])
        ref = (tags.get("ref") or "").replace(" ", "")
        names = [n for n in ref.split("/") if n] if "/" in ref else []
        ends = []
        for idx, (name, th, hdg) in enumerate((
            (names[0] if names else _runway_name(heading), pts[0], heading),
            (names[1] if len(names) > 1 else _runway_name(heading + 180), pts[-1],
             (heading + 180) % 360),
        )):
            ends.append({
                "name": name,
                "heading": round(hdg, 1),
                "threshold": [round(th[0], 6), round(th[1], 6)],
                "index": idx,
            })
        out.append({
            "ref": ref or f"{ends[0]['name']}/{ends[1]['name']}",
            "length_m": int(length),
            "width_m": _int(tags.get("width")),
            "surface": tags.get("surface") or "",
            "lit": tags.get("lit") == "yes",
            "geometry": [[round(p[0], 6), round(p[1], 6)] for p in pts],
            "ends": ends,
        })
    out.sort(key=lambda r: -r["length_m"])
    return out


def _int(value: Any) -> int | None:
    try:
        return int(float(str(value).replace("m", "").strip()))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- wind
async def fetch_wind(lat: float, lon: float, refresh: bool = False) -> dict | None:
    key = f"wind:{lat:.2f},{lon:.2f}"
    if not refresh:
        cached = db.cache_get(key)
        if cached:
            cached["cached"] = True
            return cached
    cfg = config.provider_cfg("weather_meteo")
    if not cfg.get("enabled", True):
        return None
    base = (cfg.get("base_url") or "https://api.open-meteo.com/v1/forecast").rstrip("/")
    url = base + "?" + urlencode({
        "latitude": f"{lat:.3f}", "longitude": f"{lon:.3f}",
        "current": "wind_speed_10m,wind_direction_10m,wind_gusts_10m",
        "timezone": "UTC",
    })
    try:
        payload = await net.get_json(url, provider="weather_meteo",
                                     timeout=float(cfg.get("timeout") or 12), retries=2)
    except ProviderError:
        return None
    cur = payload.get("current") or {}
    if cur.get("wind_direction_10m") is None:
        return None
    speed_kmh = float(cur.get("wind_speed_10m") or 0)
    wind = {
        "dir": round(float(cur["wind_direction_10m"]), 0),
        "speed_kmh": round(speed_kmh, 1),
        "speed_kt": round(speed_kmh / 1.852, 1),
        "gust_kmh": round(float(cur.get("wind_gusts_10m") or 0), 1),
        "observed": cur.get("time") or "",
        "source": "Open-Meteo",
        "cached": False,
    }
    db.cache_set(key, wind, WIND_TTL)
    return wind


# ---------------------------------------------------------------- solar
def solar_position(lat: float, lon: float, ts: float, tz_name: str = "UTC") -> dict:
    when = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    doy = when.timetuple().tm_yday
    hour = when.hour + when.minute / 60 + when.second / 3600
    gamma = 2 * math.pi / 365 * (doy - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
                       - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma))
    decl = (0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma)
            - 0.006758 * math.cos(2 * gamma) + 0.000907 * math.sin(2 * gamma)
            - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma))
    tst = (hour * 60 + eqtime + 4 * lon) % 1440
    ha = math.radians(tst / 4 - 180)
    phi = math.radians(lat)
    cosz = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(ha)
    cosz = max(-1.0, min(1.0, cosz))
    elevation = 90 - math.degrees(math.acos(cosz))
    azimuth = (math.degrees(math.atan2(
        math.sin(ha), math.cos(ha) * math.sin(phi) - math.tan(decl) * math.cos(phi)
    )) + 180) % 360

    zone = _zone(tz_name)

    def _clock(minutes_utc: float) -> str:
        midnight = dt.datetime.fromtimestamp(ts, dt.timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return (midnight + dt.timedelta(minutes=minutes_utc)).astimezone(zone).strftime("%H:%M")

    cos_h0 = (math.cos(math.radians(90.833)) / (math.cos(phi) * math.cos(decl))
              - math.tan(phi) * math.tan(decl))
    if -1 <= cos_h0 <= 1:
        h0 = math.degrees(math.acos(cos_h0))
        sunrise = _clock(720 - 4 * (lon + h0) - eqtime)
        sunset = _clock(720 - 4 * (lon - h0) - eqtime)
    else:
        sunrise = sunset = ""
    return {
        "azimuth": round(azimuth, 0),
        "elevation": round(elevation, 1),
        "sunrise": sunrise,
        "sunset": sunset,
        "is_day": elevation > 0,
    }


def _zone(tz_name: str):
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(tz_name or "UTC")
    except Exception:  # noqa: BLE001 - missing tzdata shouldn't break the page
        return dt.timezone.utc


def advice(runways: list[dict], wind: dict | None) -> tuple[list[dict], str, list[str]]:
    notes: list[str] = []
    scored: list[dict] = []
    for rwy in runways:
        for end in rwy["ends"]:
            item = {
                "runway": rwy["ref"], "end": end["name"],
                "heading": end["heading"], "threshold": end["threshold"],
                "headwind_kmh": None, "crosswind_kmh": None,
            }
            if wind:
                diff = math.radians(wind["dir"] - end["heading"])
                item["headwind_kmh"] = round(wind["speed_kmh"] * math.cos(diff), 1)
                item["crosswind_kmh"] = round(abs(wind["speed_kmh"] * math.sin(diff)), 1)
            scored.append(item)

    active = ""
    if wind and scored:
        best = max(scored, key=lambda e: (e["headwind_kmh"] or -999, -(e["crosswind_kmh"] or 0)))
        active = best["end"]
        if wind["speed_kt"] < 3:
            notes.append(f"当前静风（{wind['speed_kt']} kt），跑道由机场流控决定，"
                         f"通常沿用上一时段方向，{active} 概率略高。")
        else:
            notes.append(
                f"{_compass(wind['dir'])}风 {wind['speed_kt']} kt，逆风分量最大的跑道端是 "
                f"{best['runway']} 的 {best['end']}（逆风 {best['headwind_kmh']} km/h，"
                f"侧风 {best['crosswind_kmh']} km/h）。"
            )
            if (best["crosswind_kmh"] or 0) > 25:
                notes.append("侧风偏大，实际可能改用其他跑道或限制机型，请以 ATIS/塔台为准。")
    elif scored:
        notes.append("未取到实时风况，以下按跑道几何给出双向建议。")

    return scored, active, notes


def _compass(deg: float) -> str:
    names = ["北", "东北偏北", "东北", "东北偏东", "东", "东南偏东", "东南", "东南偏南",
             "南", "西南偏南", "西南", "西南偏西", "西", "西北偏西", "西北", "西北偏北"]
    return names[int((deg % 360) / 22.5 + 0.5) % 16]


async def airport_board(airport: dict, at: float | None = None,
                        refresh: bool = False) -> dict:
    """Everything the spotting page needs for one airport."""
    lat, lon = float(airport["lat"]), float(airport["lon"])
    key = airport.get("icao") or airport.get("iata") or f"{lat},{lon}"
    ts = at or time.time()
    notes: list[str] = []
    source = ""
    runways: list[dict] = []
    try:
        runways, source = await fetch_runways(lat, lon, key, refresh=refresh)
    except ProviderError as exc:
        notes.append(f"跑道数据获取失败：{exc}")

    wind = await fetch_wind(lat, lon, refresh=refresh)
    scored, active, wind_notes = advice(runways, wind)
    notes.extend(wind_notes)
    if not runways:
        notes.append("没有跑道数据时仍可添加自定义机位；也可在设置里换一个 Overpass 镜像。")

    sun = solar_position(lat, lon, ts, airport.get("timezone") or "UTC")
    iata = (airport.get("iata") or airport.get("icao") or "").upper()
    custom = db.spot_list(iata) if iata else []
    for spot in custom:
        spot["auto"] = False
        spot["kind_label"] = spot.get("side") or "自定义"

    return {
        "airport": airport,
        "runways": runways,
        "ends": scored,
        "active_runway": active,
        "wind": wind,
        "custom_spots": custom,
        "sun": sun,
        "advice": notes,
        "source": source,
        "cached": source == "cache",
        "generated_at": int(ts),
    }
