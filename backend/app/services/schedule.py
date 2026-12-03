"""Schedule retrieval with provider fallback and per-attempt reporting."""
from __future__ import annotations

import asyncio
import datetime as dt
import time
from typing import Any

from .. import db
from ..errors import ProviderError
from ..providers import registry
from ..providers.base import ScheduleRow

# A dead upstream shouldn't cost 18s on every cache miss: remember recent
# failures for a couple of minutes and skip straight to the next source.
_FAILED: dict[str, tuple[float, str]] = {}
COOLDOWN_S = 120
# Local, always-available sources: a bad airport argument is not a dead upstream.
_NO_COOLDOWN: set[str] = set()


def _key(provider_id: str, airport_iata: str, day: dt.date) -> str:
    # Per airport + date: a failure for NKG must not poison the PVG board.
    return f"{provider_id}:{airport_iata.upper()}:{day.isoformat()}"


def _cooling_down(provider_id: str) -> str | None:
    hit = _FAILED.get(provider_id)
    if not hit:
        return None
    at, message = hit
    if time.monotonic() - at > COOLDOWN_S:
        _FAILED.pop(provider_id, None)
        return None
    return message


async def fetch(airport_iata: str, day: dt.date) -> tuple[list[dict[str, Any]], list[dict]]:
    attempts: list[dict] = []
    last_error = ""
    for provider in registry.for_capability("schedule"):
        if not provider.configured():
            attempts.append({"provider": provider.id, "ok": False, "ms": 0, "count": 0,
                             "error": "未配置密钥，跳过"})
            continue
        cooling = (_cooling_down(_key(provider.id, airport_iata, day))
                   if provider.id not in _NO_COOLDOWN else None)
        if cooling:
            attempts.append({"provider": provider.id, "ok": False, "ms": 0, "count": 0,
                             "error": f"近期失败，跳过（{cooling[:40]}）"})
            last_error = cooling
            continue
        started = time.monotonic()
        budget = float(provider.cfg.get("timeout") or 45)
        try:
            # hard budget per provider: a hung upstream must not hang the UI
            rows = await asyncio.wait_for(provider.fetch(airport_iata, day), timeout=budget)
        except (ProviderError, asyncio.TimeoutError) as exc:
            ms = int((time.monotonic() - started) * 1000)
            message = str(exc) or f"超时（{budget:.0f}s）"
            attempts.append({"provider": provider.id, "ok": False, "ms": ms,
                             "count": 0, "error": message})
            db.log_provider(provider.id, False, ms, message)
            if provider.id not in _NO_COOLDOWN:
                _FAILED[_key(provider.id, airport_iata, day)] = (time.monotonic(), message)
            last_error = message
            continue
        ms = int((time.monotonic() - started) * 1000)
        attempts.append({"provider": provider.id, "ok": bool(rows), "ms": ms,
                         "count": len(rows), "error": "" if rows else "无数据"})
        db.log_provider(provider.id, bool(rows), ms, f"{len(rows)} rows")
        if rows:
            _FAILED.pop(_key(provider.id, airport_iata, day), None)
            for row in rows:
                db.remember_flight(row.flight_no, row.reg, row.type, row.airline)
            return [r.as_dict() for r in rows], attempts
        last_error = last_error or "所有时刻表数据源均无数据"
    raise ProviderError("schedule", last_error or "没有可用的时刻表数据源")


def filter_direction(rows: list[dict], direction: str) -> list[dict]:
    if direction in ("arr", "dep"):
        return [r for r in rows if r["mode"] == direction]
    return rows


def sort_rows(rows: list[ScheduleRow] | list[dict]) -> list:
    def t(r):
        return (r["time_utc"] if isinstance(r, dict) else r.time_utc) or 0

    return sorted(rows, key=t)
