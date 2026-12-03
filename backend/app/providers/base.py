"""Provider contract shared by every data source."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from .. import config
from ..errors import ProviderError


@dataclass
class ScheduleRow:
    """One planned movement at an airport, normalised across sources."""

    flight_no: str
    mode: str                      # "arr" | "dep"
    time_utc: int | None = None
    callsign: str = ""
    airline: str = ""
    type: str = ""
    reg: str = ""
    hex: str = ""
    other_iata: str = ""
    status: str = ""
    source: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "flight_no": self.flight_no,
            "mode": self.mode,
            "time_utc": self.time_utc,
            "callsign": self.callsign,
            "airline": self.airline,
            "type": self.type,
            "reg": self.reg,
            "hex": self.hex,
            "other_iata": self.other_iata,
            "status": self.status,
            "source": self.source,
        }


@dataclass
class Provider:
    id: str = ""
    capability: str = ""

    def __init__(self, cfg: dict[str, Any] | None = None):
        self.cfg = cfg or config.provider_cfg(self.id)

    @property
    def timeout(self) -> float:
        return float(self.cfg.get("timeout") or 30)

    def configured(self) -> bool:
        """False when the source cannot run yet (missing key). Default: ready."""
        return True

    async def health(self) -> dict[str, Any]:
        raise NotImplementedError

    def _err(self, message: str, status: int | None = None) -> ProviderError:
        return ProviderError(self.id, message, status)


def parse_dt_any(value: Any, tz_name: str = "UTC") -> int | None:
    """Best-effort timestamp normalisation for third-party payloads."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        if v > 1e12:      # milliseconds
            v /= 1000.0
        if v > 1e8:
            return int(v)
        return None
    text = str(value).strip().replace("/", "-").replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            naive = dt.datetime.strptime(text[: len(fmt) + 2].strip(), fmt)
        except ValueError:
            continue
        try:
            from zoneinfo import ZoneInfo

            zone = ZoneInfo(tz_name or "UTC")
        except Exception:
            zone = dt.timezone.utc
        return int(naive.replace(tzinfo=zone).timestamp())
    return None


def day_bounds_utc(day: dt.date) -> tuple[int, int]:
    start = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc)
    return int(start.timestamp()), int(start.timestamp()) + 86400
