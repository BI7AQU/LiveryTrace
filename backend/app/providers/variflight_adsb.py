"""Variflight ADS-B open API.

Auth: POST /api/auth/token with clientId + secretKey -> accessToken (30 min).
Business call: POST /api/aircraft-position/in-circle with the Bearer token.

Only the endpoints documented by the provider are implemented. The aircraft
positions payload does not include aircraft age or a timetable, so nothing here
tries to derive them.
"""
from __future__ import annotations

import math
import time
from typing import Any

from .. import config, db, net
from ..errors import ProviderError
from .base import Provider

EARTH_M = 6371000.0


def _pick(row: dict[str, Any], *keys: str) -> Any:
    """Case-insensitive first-hit lookup for loosely documented payloads."""
    flat = {str(k).lower(): v for k, v in row.items()}
    for key in keys:
        value = flat.get(key.lower())
        if value not in (None, ""):
            return value
    return None


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_M * math.asin(min(1.0, math.sqrt(h)))


def _rows(payload: Any) -> list[dict[str, Any]]:
    """Accept a bare list or the usual {code,msg,data:[...]} envelopes."""
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("list", "aircrafts", "aircraft", "positions", "rows", "data", "items"):
            value = data.get(key)
            if isinstance(value, list):
                return [r for r in value if isinstance(r, dict)]
        return [data]
    for key in ("list", "aircrafts", "aircraft", "positions", "rows", "items"):
        value = payload.get(key)
        if isinstance(value, list):
            return [r for r in value if isinstance(r, dict)]
    return []


class VariflightAdsb(Provider):
    id = "variflight_adsb"
    capability = "adsb"

    @property
    def base(self) -> str:
        return (self.cfg.get("base_url") or "https://adsbapi.variflight.com/adsb-data").rstrip("/")

    def credentials(self) -> tuple[str, str]:
        return ((self.cfg.get("client_id") or "").strip(),
                (self.cfg.get("secret_key") or "").strip())

    def configured(self) -> bool:
        cid, secret = self.credentials()
        return bool(cid and secret)

    async def token(self, force: bool = False) -> str:
        cid, secret = self.credentials()
        if not cid or not secret:
            raise ProviderError(self.id, "未配置 clientId / secretKey，请到「设置 → 数据源」填写")
        key = f"vf_adsb_token:{cid[-8:]}"
        if not force:
            cached = db.cache_get(key)
            if cached and cached.get("accessToken"):
                return cached["accessToken"]

        payload = await net.post_json(
            f"{self.base}/api/auth/token",
            {"clientId": cid, "secretKey": secret},
            provider=self.id,
            timeout=float(self.cfg.get("timeout") or 25),
            retries=2,
        )
        code = payload.get("code") if isinstance(payload, dict) else None
        data = (payload.get("data") or {}) if isinstance(payload, dict) else {}
        token = data.get("accessToken") or data.get("access_token")
        if code not in (200, "200", None) or not token:
            message = (payload.get("msg") if isinstance(payload, dict) else "") or "换取 token 失败"
            if str(code) == "401":
                message = "clientId 或 secretKey 错误（401）"
            elif str(code) == "403":
                message = "客户端凭证已禁用或过期（403）"
            raise ProviderError(self.id, message, int(code) if str(code).isdigit() else None)

        ttl = int(_num(data.get("expiresIn")) or 1800)
        db.cache_set(key, {"accessToken": token, "at": int(time.time())},
                     max(60, ttl - 90))
        return token

    async def nearby(self, lat: float, lon: float, radius_m: int = 30000) -> list[dict[str, Any]]:
        token = await self.token()
        payload = await net.post_json(
            f"{self.base}/api/aircraft-position/in-circle",
            {"lon": f"{lon:.5f}", "lat": f"{lat:.5f}", "radius": str(int(radius_m))},
            provider=self.id,
            timeout=float(self.cfg.get("timeout") or 25),
            retries=2,
            headers={"Authorization": f"Bearer {token}"},
        )
        code = payload.get("code") if isinstance(payload, dict) else None
        if str(code) == "401":
            # cached token may have been revoked; retry once with a fresh one
            token = await self.token(force=True)
            payload = await net.post_json(
                f"{self.base}/api/aircraft-position/in-circle",
                {"lon": f"{lon:.5f}", "lat": f"{lat:.5f}", "radius": str(int(radius_m))},
                provider=self.id,
                timeout=float(self.cfg.get("timeout") or 25),
                retries=1,
                headers={"Authorization": f"Bearer {token}"},
            )
            code = payload.get("code") if isinstance(payload, dict) else None
        if code not in (200, "200", None):
            messages = {
                "401": "token 无效或已过期（401）",
                "402": "账户可用余额不足（402）",
                "403": "用户账户不存在（403）",
                "404": "接口未配置或已禁用（404）",
            }
            message = messages.get(str(code)) or (
                (payload.get("msg") if isinstance(payload, dict) else "") or f"接口返回 code={code}"
            )
            raise ProviderError(self.id, message, int(code) if str(code).isdigit() else None)

        out: list[dict[str, Any]] = []
        for row in _rows(payload):
            pos = row.get("position") if isinstance(row.get("position"), dict) else {}
            plane_lat = _num(_pick(row, "lat", "latitude") or _pick(pos, "lat"))
            plane_lon = _num(_pick(row, "lng", "lon", "longitude") or _pick(pos, "lng", "lon"))
            if plane_lat is None or plane_lon is None:
                continue
            reg = str(_pick(row, "reg", "registration", "aircraftNumber", "anum",
                            "tail", "tailNumber", "acReg") or "").upper().replace(" ", "")
            alt = _num(_pick(row, "height", "altitude", "alt", "altM"))
            speed = _num(_pick(row, "speed", "gs", "groundSpeed"))
            out.append({
                "reg": reg,
                "flight_no": str(_pick(row, "flightNo", "fnum", "flight_no", "flight",
                                       "callsign") or "").upper().replace(" ", ""),
                "dep": str(_pick(row, "dep", "departure", "origin") or "").upper(),
                "arr": str(_pick(row, "arr", "arrival", "destination") or "").upper(),
                "lat": round(plane_lat, 5),
                "lon": round(plane_lon, 5),
                "alt_m": round(alt, 0) if alt is not None else None,
                "speed_kmh": round(speed, 0) if speed is not None else None,
                "heading": _num(_pick(row, "angle", "heading", "track", "course")),
                "vspeed": _num(_pick(row, "vspeed", "verticalSpeed")),
                "photo": _pick(row, "pic", "photo", "image"),
                "updated_at": _pick(row, "updatetime", "updateTime", "timestamp"),
                "distance_km": round(_distance_m(lat, lon, plane_lat, plane_lon) / 1000, 1),
            })
        out.sort(key=lambda r: r["distance_km"])
        return out

    async def health(self) -> dict[str, Any]:
        started = time.monotonic()
        token = await self.token(force=True)
        ms = int((time.monotonic() - started) * 1000)
        return {"ok": bool(token), "ms": ms,
                "message": f"access_token 获取成功（{token[:6]}…，有效期 30 分钟）"}
