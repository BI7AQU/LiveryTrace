"""Painted-aircraft catalogue.

Four layers, merged by registration:

0. ``$LT_DATA_DIR/painted_crawl.json`` — what the crawler last pulled from
   Variflight's public painted-aircraft case page (see ``painted_crawl``). It
   wins over the shipped seed because it is newer.
1. ``painted.seed.json`` — the snapshot shipped with the app. Names, registrations
   and image links come from the Variflight painted-aircraft case gallery that the
   user supplied; airline is parsed from the name prefix.
2. the local livery registry (SQLite) — fills airline / aircraft type / notes.
3. ``$LT_DATA_DIR/painted_aircraft.json`` — an optional snapshot imported from a
   real query result. This is the only layer allowed to carry aircraft age and
   flight legs, because those must come from a real response.

Nothing here invents values. A field that no source provided stays empty and the
API reports it under ``missing`` so the UI can say "数据源未提供" instead of
guessing.
"""
from __future__ import annotations

import json
import re
import threading
import time
from typing import Any

from .. import config, db
from . import painted_crawl

SEED_PATH = config.STATIC_DATA_DIR / "painted.seed.json"
SNAPSHOT_PATH = config.DATA_DIR / "painted_aircraft.json"
CRAWL_PATH = painted_crawl.CACHE_PATH

_lock = threading.RLock()
_cache: dict[str, Any] = {"key": None, "payload": None}


def normalize(reg: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (reg or "").upper())


def _read(path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _mtime(path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def load(force: bool = False) -> dict[str, Any]:
    key = (_mtime(SEED_PATH), _mtime(SNAPSHOT_PATH), _mtime(CRAWL_PATH),
           len(db.liveries_all()))
    with _lock:
        if not force and _cache["key"] == key and _cache["payload"]:
            return _cache["payload"]

    seed = _read(SEED_PATH)
    snapshot = _read(SNAPSHOT_PATH)
    crawled = _read(CRAWL_PATH)
    registry = {normalize(r["reg"]): r for r in db.liveries_all()}

    items: dict[str, dict] = {}
    order = 0

    def add(raw: dict, layer: str) -> None:
        nonlocal order
        order += 1
        reg = (raw.get("reg") or "").strip().upper()
        if not reg:
            return
        norm = normalize(reg)
        item = items.setdefault(norm, {
            "reg": reg, "name": "", "paint_name": "", "airline": "",
            "aircraft_type": "", "age": "", "age_source": "",
            "image_url": "", "image_source": "", "source_url": "",
            "notes": "", "flights": [], "snapshot_at": "",
            "layers": [], "local_registry": False, "_order": order,
        })
        for field in ("name", "paint_name", "airline", "aircraft_type", "age",
                      "image_url", "image_source", "source_url", "notes",
                      "snapshot_at"):
            value = raw.get(field)
            if value and not item.get(field):
                item[field] = value
        if raw.get("age"):
            item["age_source"] = raw.get("age_source") or layer
        if raw.get("flights"):
            item["flights"] = raw["flights"]
            item["snapshot_at"] = raw.get("snapshot_at") or item["snapshot_at"]
        if raw.get("local_registry"):
            item["local_registry"] = True
        if layer not in item["layers"]:
            item["layers"].append(layer)

    for entry in crawled.get("items") or []:
        add(entry, "crawl")
    for entry in seed.get("items") or []:
        add(entry, "catalog")
    for entry in snapshot.get("items") or []:
        add(entry, "snapshot")

    for norm, item in items.items():
        reg_row = registry.get(norm)
        if reg_row:
            item["local_registry"] = True
            item["airline"] = item["airline"] or reg_row.get("airline") or ""
            item["aircraft_type"] = item["aircraft_type"] or reg_row.get("aircraft") or ""
            item["notes"] = item["notes"] or reg_row.get("notes") or ""
            item["paint_name"] = item["paint_name"] or reg_row.get("livery") or ""
            if "local" not in item["layers"]:
                item["layers"].append("local")
        item["name"] = item["name"] or item["paint_name"] or "特殊涂装"
        item["paint_name"] = item["paint_name"] or item["name"]
        item["airliners_url"] = (
            "https://www.airliners.net/search?keywords=" + (item["reg"] or "")
        )
        item["missing"] = [
            label for label, value in (
                ("航司", item["airline"]), ("机型", item["aircraft_type"]),
                ("机龄", item["age"]), ("关联航班", item["flights"]),
                ("实拍图片", item["image_url"]),
            ) if not value
        ]
        item["has_mcp"] = "snapshot" in item["layers"]

    ordered = sorted(
        items.values(),
        key=lambda i: (0 if i["image_url"] else 1, i["_order"], i["reg"]),
    )
    for item in ordered:
        item.pop("_order", None)
    with_flights = sum(1 for i in ordered if i["flights"])
    payload = {
        "generated_at": seed.get("generated_at") or "",
        "source": seed.get("source") or "https://cmcp.variflight.com/cases/painted-aircraft/",
        "items": ordered,
        "count": len(ordered),
        "snapshot": {
            "present": bool(snapshot.get("items")),
            "fetched_at": snapshot.get("fetched_at") or "",
            "source": snapshot.get("source") or "",
            "items": len(snapshot.get("items") or []),
            "path": str(SNAPSHOT_PATH),
        },
        "cache": {
            "present": bool(crawled.get("items")),
            "fetched_at": crawled.get("fetched_at") or "",
            "source": crawled.get("source") or "",
            "source_kind": crawled.get("source_kind") or "",
            "items": len(crawled.get("items") or []),
            "checksum": crawled.get("checksum") or "",
            "diff": crawled.get("diff") or {},
            "path": str(CRAWL_PATH),
        },
        "coverage": {
            "with_image": sum(1 for i in ordered if i["image_url"]),
            "with_airline": sum(1 for i in ordered if i["airline"]),
            "with_type": sum(1 for i in ordered if i["aircraft_type"]),
            "with_age": sum(1 for i in ordered if i["age"]),
            "with_flights": with_flights,
        },
        "note": (
            "飞常准 ADS-B 实时位置接口只提供位置/高度/航班号，不提供机龄与航班计划。"
            + ("补充快照已导入，航段按快照显示。" if with_flights
               else "未导入补充快照，页面不显示也不会推测机龄与关联航班。")
            + (f" 名录已于 {crawled['fetched_at'][:10]} 从官网同步 {len(crawled.get('items') or [])} 条。"
               if crawled.get("fetched_at") else "")
        ),
    }
    _cache.update({"key": key, "payload": payload})
    return payload


def snapshot_template() -> dict[str, Any]:
    """Optional enrichment snapshot written to $LT_DATA_DIR/painted_aircraft.json."""
    return {
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": "manual-snapshot",
        "items": [{
            "reg": "B-2006",
            "paint_name": "爱中国",
            "airline": "中国国际航空",
            "aircraft_type": "B777-300ER",
            "age": "9.1 年",
            "age_source": "数据源返回字段",
            "snapshot_at": "2026-12-02T20:00:00+08:00",
            "flights": [{
                "flight_no": "CA1883",
                "route": "PEK 北京首都 → PVG 上海浦东",
                "scheduled": "2026-12-03 08:00 → 10:20",
                "actual": "",
                "status": "计划",
            }],
        }],
    }
