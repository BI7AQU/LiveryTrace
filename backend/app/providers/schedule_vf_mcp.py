"""Timetable through Variflight's Aviation MCP (``ai.variflight.com``).

The service exposes MCP tools over JSON-RPC; the one that fits a spotting board
is ``searchFlightsByDepArr`` — direct flights for an airport pair and a date,
including aircraft type and scheduled/actual times.

An airport board needs one side only (all arrivals at PVG, all departures from
PVG), which is what this provider asks for: first ``arr``, then ``dep``. If the
server insists on both sides the error text is surfaced verbatim instead of
being swallowed, so the settings page can show what the upstream said.

Auth: ``X-API-Key`` (create one at https://ai.variflight.com/keys).
"""
from __future__ import annotations

import datetime as dt
import json
import time
from typing import Any

from ..data import airports_repo
from ..errors import ProviderError
from ..services.mcp import MCPClient, MCPError
from .base import Provider, ScheduleRow

TOOL = "searchFlightsByDepArr"

_FLIGHT_NUMBER = ("fnum", "flightNo", "flight_no", "flightNumber", "fno",
                  "flightCode", "number")
_AIRLINE = ("airline", "airlineName", "airline_name", "carrier", "company")
_TYPE = ("craftType", "aircraftType", "aircraft_type", "planeType", "acType",
         "type", "equipment")
_REG = ("reg", "tailNo", "tail_no", "anum", "aircraftNumber", "aircraftReg",
        "registration")
_STATUS = ("status", "flightStatus", "flight_status", "state", "statusText")
_DEP = ("dep", "depAirport", "dep_iata", "departure", "org", "orgAirport",
        "depAirportCode", "depCode", "departureAirport")
_ARR = ("arr", "arrAirport", "arr_iata", "arrival", "dst", "dstAirport",
        "arrAirportCode", "arrCode", "arrivalAirport")
_TIME_CANDIDATES = {
    "dep": ("std", "schedDep", "scheduledDep", "planDepTime", "depTime",
            "depScheduled", "depPlanTime", "offTime", "takeOffTime"),
    "arr": ("sta", "schedArr", "scheduledArr", "planArrTime", "arrTime",
            "arrScheduled", "arrPlanTime", "landTime", "onTime"),
}


def _first(row: dict, keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def _iata(value: Any) -> str:
    if isinstance(value, dict):
        value = (value.get("iata") or value.get("code") or value.get("iataCode")
                 or value.get("airport") or "")
    text = str(value or "").strip().upper()
    return text[-3:] if len(text) > 3 and text[-3:].isalpha() else text


def _find_list(node: Any, depth: int = 0) -> list[dict]:
    """Depth-first search for the first list of flight-like dicts."""
    if depth > 4:
        return []
    if isinstance(node, list):
        if node and all(isinstance(i, dict) for i in node):
            return node
        for item in node:
            found = _find_list(item, depth + 1)
            if found:
                return found
        return []
    if isinstance(node, dict):
        for key in ("data", "flights", "list", "items", "rows", "result",
                    "results", "records", "content"):
            if key in node:
                found = _find_list(node[key], depth + 1)
                if found:
                    return found
        for value in node.values():
            found = _find_list(value, depth + 1)
            if found:
                return found
    return []


def _parse_dt(value: Any, day: dt.date, tz_name: str) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        stamp = float(value)
        return int(stamp / 1000) if stamp > 1e11 else int(stamp)
    text = str(value).strip()
    try:
        zone = dt.ZoneInfo(tz_name) if tz_name else dt.timezone.utc
    except Exception:  # noqa: BLE001 - unknown tz, fall back to UTC
        zone = dt.timezone.utc
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M"):
        try:
            return int(dt.datetime.strptime(text[:19], fmt).replace(tzinfo=zone).timestamp())
        except ValueError:
            continue
    try:  # ISO 8601, may carry an offset
        parsed = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=zone)
        return int(parsed.timestamp())
    except ValueError:
        pass
    if len(text) == 5 and text[2] == ":":     # "08:35" -> local time that day
        try:
            hour, minute = int(text[:2]), int(text[3:])
            return int(dt.datetime(day.year, day.month, day.day, hour, minute,
                                   tzinfo=zone).timestamp())
        except ValueError:
            return None
    return None


class VfMcpSchedule(Provider):
    id = "schedule_vf_mcp"
    capability = "schedule"

    def configured(self) -> bool:
        return bool((self.cfg.get("api_key") or "").strip())

    def _client(self) -> MCPClient:
        key = (self.cfg.get("api_key") or "").strip()
        if not key:
            raise ProviderError(
                self.id,
                "未配置 API Key：到「设置 → 数据源」填写，或在控制台创建后"
                "写入 VARIFLIGHT_AI_KEY",
            )
        base = (self.cfg.get("base_url") or "https://ai.variflight.com/servers/aviation/mcp").strip()
        return MCPClient(base, key, provider=self.id, timeout=self.timeout)

    async def fetch(self, iata: str, day: dt.date) -> list[ScheduleRow]:
        client = self._client()
        rows: list[ScheduleRow] = []
        errors: list[str] = []
        for mode, key in (("arr", "arr"), ("dep", "dep")):
            args = {
                "date": day.isoformat(),
                key: iata.upper(),
                "limit": int(self.cfg.get("limit") or 100),
                "offset": 0,
                "detail": "full",
            }
            try:
                text, structured = await client.call_tool(TOOL, args)
            except MCPError as exc:
                errors.append(f"{key}={iata}: {exc}")
                continue
            rows.extend(self._parse(text, structured, mode, iata))
        if not rows and errors:
            raise ProviderError(self.id, "；".join(errors)[:400])
        return rows

    # ---------------------------------------------------------------- parse
    def _parse(self, text: str, structured: Any, mode: str,
               iata: str) -> list[ScheduleRow]:
        payload: Any = structured
        if payload is None:
            payload = _loads(text)
        flights = _find_list(payload)
        if not flights and text:
            flights = _find_list(_loads(text))
        tz_name = self._timezone(iata)
        day = dt.date.today()
        out: list[ScheduleRow] = []
        for item in flights:
            row = self._row(item, mode, tz_name, day)
            if row:
                out.append(row)
        return out

    def _timezone(self, iata: str) -> str:
        try:
            ap = airports_repo.resolve(iata)
            return (ap or {}).get("timezone") or "Asia/Shanghai"
        except Exception:  # noqa: BLE001 - tz is a nicety, not a requirement
            return "Asia/Shanghai"

    def _row(self, item: dict, mode: str, tz_name: str,
             day: dt.date) -> ScheduleRow | None:
        number = str(_first(item, _FLIGHT_NUMBER) or "").strip().upper()
        if not number:
            return None
        stamp = None
        primary, secondary = ("dep", "arr") if mode == "dep" else ("arr", "dep")
        for key in _TIME_CANDIDATES[primary]:
            stamp = _parse_dt(item.get(key), day, tz_name)
            if stamp:
                break
        if stamp is None:
            for key in _TIME_CANDIDATES[secondary]:
                stamp = _parse_dt(item.get(key), day, tz_name)
                if stamp:
                    break
        dep = _iata(_first(item, _DEP))
        arr = _iata(_first(item, _ARR))
        other = dep if mode == "arr" else arr
        if not other:
            other = arr if mode == "arr" else dep
        return ScheduleRow(
            flight_no=number,
            mode=mode,
            time_utc=stamp,
            callsign=str(_first(item, ("callsign", "callSign")) or "").upper(),
            airline=str(_first(item, _AIRLINE) or "").strip(),
            type=str(_first(item, _TYPE) or "").upper()[:12],
            reg=str(_first(item, _REG) or "").strip().upper(),
            hex="",
            other_iata=other,
            status=str(_first(item, _STATUS) or "").strip()[:40],
            source=self.id,
        )

    async def health(self) -> dict[str, Any]:
        started = time.monotonic()
        client = self._client()
        tools = await client.list_tools()
        names = [t.get("name") for t in tools if t.get("name")]
        ms = int((time.monotonic() - started) * 1000)
        if TOOL not in names:
            return {
                "ok": False,
                "ms": ms,
                "message": f"已连接，但工具列表里没有 {TOOL}：{', '.join(names[:12])}",
            }
        return {
            "ok": True,
            "ms": ms,
            "message": f"已连接，发现 {len(names)} 个工具（含 {TOOL}）",
        }


def _loads(text: str) -> Any:
    """Parse JSON that may sit inside prose or a ```json fenced block."""
    from .. import net

    parsed = net.extract_json(text)
    return None if parsed is net._FAILED else parsed
