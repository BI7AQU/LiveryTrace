"""Keyless live traffic from adsb.lol (community ADS-B aggregator).

No account, no key, no Cloudflare. Coverage is volunteer-fed, so it is dense
over Europe/US and thin over mainland China — the endpoint reports how many
aircraft it actually saw rather than pretending the sky is empty.

API: ``GET {base}/v2/point/{lat}/{lon}/{radius_nm}`` -> ``{"ac": [...], ...}``
"""
from __future__ import annotations

import math
import time
from typing import Any

from .. import net
from .base import Provider

_NM_PER_KM = 0.539957


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class AdsbLolLive(Provider):
    id = "adsb_lol"
    capability = "adsb"

    def configured(self) -> bool:
        return True          # public endpoint, no credentials

    async def nearby(self, lat: float, lon: float, radius_m: int = 30000) -> list[dict]:
        base = (self.cfg.get("base_url") or "https://api.adsb.lol/v2/point").rstrip("/")
        radius_nm = max(1, min(int(radius_m / 1000 * _NM_PER_KM) + 1, 250))
        url = f"{base}/{lat:.4f}/{lon:.4f}/{radius_nm}"
        payload = await net.get_json(url, provider=self.id, timeout=self.timeout)

        rows: list[dict] = []
        for ac in payload.get("ac") or []:
            alat, alon = _num(ac.get("lat")), _num(ac.get("lon"))
            if alat is None or alon is None:
                continue
            altitude = ac.get("alt_baro")
            on_ground = altitude == "ground"
            rows.append({
                "reg": (ac.get("r") or "").strip().upper(),
                "flight_no": (ac.get("flight") or "").strip().upper(),
                "hex": (ac.get("hex") or "").strip().lower(),
                "type": (ac.get("t") or "").strip().upper(),
                "lat": alat,
                "lon": alon,
                "altitude_ft": 0 if on_ground else int(_num(altitude) or 0),
                "on_ground": on_ground,
                "speed_kt": _num(ac.get("gs")),
                "heading": _num(ac.get("track")),
                "vertical_fpm": _num(ac.get("baro_rate")),
                "distance_km": round(_distance_km(lat, lon, alat, alon), 1),
                "seen_s": _num(ac.get("seen_pos")),
                "source": self.id,
                "updated_at": int(time.time()),
            })
        rows.sort(key=lambda r: r["distance_km"])
        return rows

    async def health(self) -> dict[str, Any]:
        started = time.monotonic()
        rows = await self.nearby(51.47, -0.46, 40000)   # Heathrow, dense coverage
        return {
            "ok": True,
            "ms": int((time.monotonic() - started) * 1000),
            "message": f"无需密钥；伦敦周边样本返回 {len(rows)} 架",
        }
