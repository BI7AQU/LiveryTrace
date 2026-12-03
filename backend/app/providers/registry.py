"""Provider factory: id -> instance, ordered by configured priority."""
from __future__ import annotations

from typing import Any

from .. import config
from .base import Provider
from .photo_planespotters import PlanespottersPhoto
from .schedule_fr24 import Fr24Schedule
from .schedule_vf_mcp import VfMcpSchedule
from .adsb_lol import AdsbLolLive
from .variflight_adsb import VariflightAdsb

_CLASSES: dict[str, type[Provider]] = {
    Fr24Schedule.id: Fr24Schedule,
    VfMcpSchedule.id: VfMcpSchedule,
    VariflightAdsb.id: VariflightAdsb,
    AdsbLolLive.id: AdsbLolLive,
    PlanespottersPhoto.id: PlanespottersPhoto,
}


def get(provider_id: str) -> Provider:
    cls = _CLASSES.get(provider_id)
    if not cls:
        raise KeyError(f"unknown provider {provider_id}")
    return cls()


def for_capability(capability: str) -> list[Provider]:
    return [get(pid) for pid, _ in config.enabled_providers(capability)]


def catalog() -> list[dict[str, Any]]:
    cfg = config.load()
    stats = {}
    try:
        from .. import db

        stats = db.provider_stats()
    except Exception:  # noqa: BLE001 - catalog must render even before first write
        pass
    out = []
    for pid, meta in config.PROVIDER_CATALOG.items():
        item = {"id": pid, **meta, "config": cfg["providers"].get(pid, {}),
                "stats": stats.get(pid, {})}
        out.append(item)
    return out
