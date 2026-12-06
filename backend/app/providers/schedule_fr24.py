"""Airport timetable from Flightradar24's public airport.json feed, via a relay.

FR24 answers plain server requests with a Cloudflare challenge, so **every**
request goes through the configured relay (``proxy``): there is no direct leg
and no browser leg any more. The relay must be reachable from the host — the
default ``https://r.jina.ai/`` prefixes the target URL, and a ``{url}``
placeholder is supported for query-style relays.
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from ..data import airports_repo
import time
from typing import Any

from .. import net
from ..errors import ProviderError
from .base import Provider, ScheduleRow

# A relay that is down should not be hammered on every board load.
_DEAD_PROXY: dict[str, float] = {}
PROXY_COOLDOWN_S = 300


class Fr24Schedule(Provider):
    id = "schedule_fr24"
    capability = "schedule"

    def _url(self, iata: str, at: int, page: int, limit: int = 100) -> str:
        base = (self.cfg.get("base_url") or "").rstrip()
        if not base:
            raise self._err("base_url 未配置")
        params = [
            f"code={iata}",
            "plugin[]=schedule",
            "plugin-setting[schedule][mode]=",
            f"plugin-setting[schedule][timestamp]={at}",
            f"page={page}",
            f"limit={limit}",
        ]
        return base + ("&" if "?" in base else "?") + "&".join(params)

    def _proxy(self) -> str:
        proxy = (self.cfg.get("proxy") or "").strip()
        if not proxy:
            raise self._err(
                "FR24 必须经代理访问：请在设置里填写 proxy（默认 https://r.jina.ai/）"
            )
        if time.monotonic() - _DEAD_PROXY.get(proxy, 0.0) < PROXY_COOLDOWN_S:
            raise self._err("代理近期连接失败，稍后再试")
        return proxy

    async def _get(self, url: str, retries: int = 2) -> Any:
        proxy = self._proxy()
        try:
            payload = await net.get_json(
                url, provider=self.id, timeout=self.timeout,
                retries=retries, proxy=proxy,
            )
        except Exception as exc:  # noqa: BLE001 - remember a broken relay
            if "HTTP" not in str(exc):
                _DEAD_PROXY[proxy] = time.monotonic()
            raise
        self.last_route = "代理"
        return payload

    @staticmethod
    def _zone(iata: str):
        """Airport-local zone: FR24's ``timestamp`` is understood in local time."""
        try:
            ap = airports_repo.resolve(iata)
            # 原始记录没有时区字段，由 public() 按国家补出来
            name = (airports_repo.public(ap).get("timezone") if ap else "") or "UTC"
            return ZoneInfo(name)
        except Exception:  # noqa: BLE001 - unknown tz must not break the fetch
            return dt.timezone.utc

    async def fetch(self, iata: str, day: dt.date) -> list[ScheduleRow]:
        # 用机场当地 12:00 作为锚点：直接用 UTC 12:00 会在 UTC+13/+14 偏移到次日，
        # 在 UTC-12 偏移到前一日，导致检索到相邻日期的时刻表。
        zone = self._zone(iata)
        noon = dt.datetime(day.year, day.month, day.day, 12, tzinfo=zone)
        at = int(noon.timestamp())
        pages = max(1, min(int(self.cfg.get("pages") or 4), 10))
        rows: list[ScheduleRow] = []
        for page in range(1, pages + 1):
            payload = await self._get(self._url(iata, at, page))
            batch, total = self._parse(payload)
            rows.extend(batch)
            if len(batch) < 100 or page >= max(1, total):
                break
        # 丢弃落到相邻日期的行（红眼航班或上游跨日），避免看板“日期对但内容是前一天”
        keep: list[ScheduleRow] = []
        for row in rows:
            if not row.time_utc:
                keep.append(row)
                continue
            local = dt.datetime.fromtimestamp(row.time_utc, zone).date()
            if local == day:
                keep.append(row)
        return keep

    # ---------------------------------------------------------------- parse
    @staticmethod
    def _find(node: Any, key: str, depth: int = 0) -> Any:
        """Depth-first lookup: FR24 (and relays) shuffle the wrapper levels."""
        if depth > 6 or node is None:
            return None
        if isinstance(node, dict):
            if key in node:
                return node[key]
            for value in node.values():
                found = Fr24Schedule._find(value, key, depth + 1)
                if found is not None:
                    return found
        elif isinstance(node, list):
            for value in node[:5]:
                found = Fr24Schedule._find(value, key, depth + 1)
                if found is not None:
                    return found
        return None

    @staticmethod
    def _find_schedule(node: Any, depth: int = 0) -> dict | None:
        """Locate the *real* schedule block (the one carrying arrivals/departures)."""
        if depth > 6 or node is None:
            return None
        if isinstance(node, dict):
            candidate = node.get("schedule")
            if isinstance(candidate, dict) and (
                "arrivals" in candidate or "departures" in candidate
            ):
                return candidate
            for value in node.values():
                found = Fr24Schedule._find_schedule(value, depth + 1)
                if found is not None:
                    return found
        elif isinstance(node, list):
            for value in node[:5]:
                found = Fr24Schedule._find_schedule(value, depth + 1)
                if found is not None:
                    return found
        return None

    @staticmethod
    def _rows_of(block: Any) -> list[dict]:
        if isinstance(block, dict):
            data = block.get("data") or block.get("flights") or []
            return [i for i in data if isinstance(i, dict)] if isinstance(data, list) else []
        if isinstance(block, list):
            return [i for i in block if isinstance(i, dict)]
        return []

    def _unwrap(self, payload: Any) -> Any:
        """Relays sometimes hand back the JSON as a string or inside a wrapper."""
        for _ in range(2):
            if isinstance(payload, str):
                payload = self._parse_body(payload)
            elif isinstance(payload, dict):
                inner = None
                if set(payload.keys()) <= {"content", "text", "data", "result", "body"}:
                    for key in ("content", "text", "data", "result", "body"):
                        if key in payload:
                            inner = payload[key]
                            break
                elif len(payload) == 1:
                    inner = next(iter(payload.values()))
                if isinstance(inner, str) and inner.lstrip().startswith(("{", "[")):
                    payload = self._parse_body(inner)
                else:
                    break
            else:
                break
        return payload

    def _parse(self, payload: Any) -> tuple[list[ScheduleRow], int]:
        payload = self._unwrap(payload)
        sched = self._find_schedule(payload)
        if not isinstance(sched, dict):
            if isinstance(payload, dict) and ("arrivals" in payload or "departures" in payload):
                sched = payload
            else:
                raise self._err(f"时刻表结构异常（返回结构：{self._shape(payload)}）")

        # page info lives on each direction block, not on the schedule itself
        total = 1
        for key in ("arrivals", "departures"):
            block = sched.get(key)
            page_info = block.get("page") if isinstance(block, dict) else None
            if isinstance(page_info, dict) and page_info.get("total"):
                total = max(total, int(page_info["total"]))
        if total == 1:
            page_info = sched.get("page")
            if isinstance(page_info, dict) and page_info.get("total"):
                total = int(page_info["total"])

        out: list[ScheduleRow] = []
        for mode, key in (("arr", "arrivals"), ("dep", "departures")):
            for item in self._rows_of(sched.get(key)):
                row = self._row(item.get("flight") or item, mode)
                if row:
                    out.append(row)
        return out, total

    def _parse_body(self, body: str) -> Any:
        parsed = net.extract_json(body)
        if parsed is net._FAILED:
            text = (body or "").strip()
            raise self._err(f"返回的不是 JSON：{text[:120]!r}")
        return parsed

    def _row(self, f: dict, mode: str) -> ScheduleRow | None:
        ident = f.get("identification") or {}
        number = ((ident.get("number") or {}).get("default") or "").strip().upper()
        callsign = (ident.get("callsign") or "").strip().upper()
        if not number and not callsign:
            return None
        aircraft = f.get("aircraft") or {}
        model = aircraft.get("model") or {}
        times = f.get("time") or {}
        pick = "arrival" if mode == "arr" else "departure"
        ts = None
        for bucket in ("scheduled", "estimated", "real"):
            ts = (times.get(bucket) or {}).get(pick)
            if ts:
                break
        airport = f.get("airport") or {}
        side = airport.get("origin" if mode == "arr" else "destination") or {}
        other = ((side.get("code") or {}).get("iata") or "").upper()
        airline = ((f.get("airline") or {}).get("name") or "").strip()
        return ScheduleRow(
            flight_no=number or callsign,
            mode=mode,
            time_utc=int(ts) if ts else None,
            callsign=callsign,
            airline=airline,
            type=(model.get("code") or "").upper(),
            reg=(aircraft.get("registration") or "").upper(),
            hex=(aircraft.get("hex") or "").lower(),
            other_iata=other,
            status=((f.get("status") or {}).get("text") or "").strip(),
            source=self.id,
        )

    @staticmethod
    def _shape(payload: Any, depth: int = 0) -> str:
        """A one-line description of what came back, for the log page."""
        if depth > 2:
            return "…"
        if isinstance(payload, list):
            return f"[{len(payload)}]"
        if isinstance(payload, dict):
            keys = sorted(payload.keys())[:6]
            if not keys:
                return "{}"
            inner = " / ".join(
                f"{k}:{Fr24Schedule._shape(payload[k], depth + 1)}" for k in keys
            )
            return "{" + inner + "}"
        text = str(payload)
        return f"{type(payload).__name__}({text[:40]!r})"

    async def health(self) -> dict[str, Any]:
        started = time.monotonic()
        if not (self.cfg.get("proxy") or "").strip():
            return {"ok": False, "ms": 0,
                    "message": "未配置代理：FR24 必须经代理访问（默认 https://r.jina.ai/）"}
        url = self._url("PVG", int(dt.datetime.now(dt.timezone.utc).timestamp()), 1, 1)
        try:
            payload = await self._get(url, retries=1)
        except Exception as exc:  # noqa: BLE001 - report, never raise from health
            detail = str(exc)
            if "Cloudflare" in detail:
                detail = "Cloudflare 拦截（代理未生效）"
            return {"ok": False, "ms": int((time.monotonic() - started) * 1000),
                    "message": detail[:200]}
        rows, _ = self._parse(payload)
        return {"ok": True, "ms": int((time.monotonic() - started) * 1000),
                "message": f"代理可用，返回 {len(rows)} 条样本"}
