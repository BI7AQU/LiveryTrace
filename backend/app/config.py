"""Runtime configuration.

Layering: DEFAULT_CONFIG -> $LT_DATA_DIR/config.json -> environment variables.
Everything the settings page edits lives here; nothing else reads env directly
except the container entrypoint.
"""
from __future__ import annotations

import copy
import json
import re
import os
import threading
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
STATIC_DATA_DIR = APP_DIR / "data"

def allow_env_proxy() -> bool:
    """Off by default: we never want HTTP(S)_PROXY to hijack upstream calls.

    Set ``LT_ALLOW_ENV_PROXY=1`` only when the host genuinely has no direct
    egress (some CI sandboxes) and the proxy is the only way out.
    """
    return (os.environ.get("LT_ALLOW_ENV_PROXY", "") or "").strip().lower() in {
        "1", "true", "yes", "on",
    }


DATA_DIR = Path(os.environ.get("LT_DATA_DIR") or (BACKEND_DIR / "data")).resolve()
CONFIG_PATH = DATA_DIR / "config.json"
DB_PATH = Path(os.environ.get("LT_DB_PATH") or (DATA_DIR / "liverytrace.db")).resolve()
PHOTO_DIR = Path(os.environ.get("LT_PHOTO_DIR") or (DATA_DIR / "photos")).resolve()
# Your own shots can live on a separate volume (NAS share, big disk, ...).



PROVIDER_CATALOG: dict[str, dict[str, Any]] = {
    "schedule_fr24": {
        "label": "Flightradar24 机场时刻表",
        "capability": "schedule",
        "requires_key": False,
        "hint": "所有请求都经 proxy 中转（Cloudflare 会拦直连）。默认 https://r.jina.ai/，"
                "也可填含 {url} 占位符的中转地址。",
        "fields": ["base_url", "proxy", "pages"],
    },
    "photo_planespotters": {
        "label": "Planespotters 机照",
        "capability": "photo",
        "requires_key": False,
        "hint": "按注册号查注册号照片，缩略图本地缓存。",
        "fields": ["base_url"],
    },
    "runway_osm": {
        "label": "OpenStreetMap 跑道数据",
        "capability": "runway",
        "requires_key": False,
        "hint": "从 Overpass 读取机场跑道几何，用于计算跑道编号、真航向与机位。"
                "结果按机场缓存 30 天。",
        "fields": ["base_url", "mirrors"],
    },
    "adsb_lol": {
        "label": "adsb.lol 实时空域（免密钥）",
        "capability": "adsb",
        "requires_key": False,
        "hint": "社区 ADS-B 聚合，无需注册。欧洲/北美覆盖密，中国大陆较稀疏；"
                "未配置飞常准 ADS-B 时的默认空域数据源。",
        "fields": ["base_url"],
    },
    "variflight_adsb": {
        "label": "飞常准 ADS-B 实时位置",
        "capability": "adsb",
        "requires_key": True,
        "hint": "用开放平台下发的 clientId / secretKey 换 access_token（有效期 30 分钟），"
                "查询机场周边在空飞机并匹配彩绘库。需在飞常准开放平台启用"
                "「圆形范围内飞机实时位置」接口且有可用余额。",
        "fields": ["base_url", "client_id", "secret_key", "radius_m"],
    },
    "weather_meteo": {
        "label": "Open-Meteo 风况",
        "capability": "weather",
        "requires_key": False,
        "hint": "零配置免密钥。用实时风向判断机场当前使用跑道（逆风起降）。",
        "fields": ["base_url"],
    },
}

DEFAULT_CONFIG: dict[str, Any] = {
    "general": {
        "default_airport": "PVG",
        "timezone": "Asia/Shanghai",
        "board_ttl": 900,        # seconds
        "max_board": 300,
        "only_special_default": True,
        "watch_airlines": [],        # 关注航司（IATA/ICAO 码）
        "watch_enabled": False,
        "airspace_radius_km": 100,   # 当前空域页面默认半径
        "airspace_refresh_s": 60,    # 当前空域页面自动刷新间隔（秒）
    },
    "auth": {
        "session_days": 7,
        "secret": "",
    },
    "map": {
        "preset": "osm",
        "tianditu_key": "",
        "amap_key": "",
        "tencent_key": "",
    },
    "providers": {
        "schedule_fr24": {
            "enabled": True, "priority": 10, "timeout": 45, "pages": 4,
            "base_url": "https://api.flightradar24.com/common/v1/airport.json",
            "proxy": "https://r.jina.ai/",
        },
        "photo_planespotters": {
            "enabled": True, "priority": 10, "timeout": 25,
            "base_url": "https://api.planespotters.net/pub/photos/reg/",
        },
        "runway_osm": {
            "enabled": True, "priority": 10, "timeout": 50,
            "base_url": "https://overpass-api.de/api/interpreter",
            "mirrors": "https://overpass.kumi.systems/api/interpreter,"
                       "https://overpass.private.coffee/api/interpreter",
        },
        "adsb_lol": {
            "enabled": True, "priority": 30, "timeout": 15,
            "base_url": "https://api.adsb.lol/v2/point",
        },
        "variflight_adsb": {
            "enabled": True, "priority": 10, "timeout": 25, "radius_m": 30000,
            "base_url": "https://adsbapi.variflight.com/adsb-data",
            "client_id": "", "secret_key": "",
        },
        "weather_meteo": {
            "enabled": True, "priority": 10, "timeout": 12,
            "base_url": "https://api.open-meteo.com/v1/forecast",
        },
    },
    "score": {
        "livery_weight": 50,
        "predicted_livery_weight": 40,
        "watch_threshold": 40,
    },
}

# env var -> (config path)
ENV_OVERRIDES: dict[str, tuple[str, ...]] = {
    "LT_DATA_DIR": (),
    "LT_SECRET": ("auth", "secret"),
    "VARIFLIGHT_ADSB_CLIENT_ID": ("providers", "variflight_adsb", "client_id"),
    "VARIFLIGHT_ADSB_SECRET_KEY": ("providers", "variflight_adsb", "secret_key"),
    "TIANDITU_KEY": ("map", "tianditu_key"),
    "AMAP_KEY": ("map", "amap_key"),
    "TENCENT_KEY": ("map", "tencent_key"),
    "LT_MAP_PRESET": ("map", "preset"),
}

_lock = threading.RLock()
_cache: dict[str, Any] | None = None


def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _apply_env(cfg: dict[str, Any]) -> dict[str, Any]:
    for env_key, path in ENV_OVERRIDES.items():
        val = os.environ.get(env_key)
        if not val or not path:
            continue
        node = cfg
        for part in path[:-1]:
            node = node.setdefault(part, {})
        node[path[-1]] = val
    return cfg


def paths() -> dict[str, str]:
    """Where everything lives — shown in the settings page and /api/health."""
    return {
        "data": str(DATA_DIR),
        "db": str(DB_PATH),
        "photos": str(PHOTO_DIR),
        "config": str(CONFIG_PATH),
    }


def ensure_dirs() -> None:
    targets = {DATA_DIR, PHOTO_DIR,
               DB_PATH.parent, CONFIG_PATH.parent}
    for p in targets:
        p.mkdir(parents=True, exist_ok=True)


CONFIG_VERSION = 12
FR24_FEED_BASE = "https://api.flightradar24.com/common/v1/airport.json"
FR24_DEFAULT_PROXY = "https://r.jina.ai/"


def _migrate_stored(cfg: dict[str, Any], stored: dict[str, Any]) -> bool:
    """One-off upgrades for config files written by older versions.

    v4: FR24 timetable served from ``airport.json`` again (repair ``base_url``).
    v5: four pages of 100 by default, otherwise a hub gets truncated.
    v6: the track feature is gone, and FR24 always goes through a relay — the
        ``browser`` field is dropped so nothing tries a direct request.
    v8: the offline demo timetable ("示例时刻表") is removed; a board without any
        working source now reports the failure instead of showing fake flights.
    v9: Variflight MCP moved to cmcp.variflight.com (Bearer auth).
    v11: the MCP timetable provider is removed entirely; drop it from stored
        configs so nothing tries to call it.
    v12: watched airlines must be two-letter IATA codes; three-letter ICAO
        entries are dropped from existing configs.
    """
    version = int((stored.get("_meta") or {}).get("version") or 1)
    if version >= CONFIG_VERSION:
        return False
    # v6: track feature removed; FR24 always goes through a relay
    providers_cfg = cfg.get("providers") or {}
    for gone in [pid for pid in providers_cfg
                 if pid.startswith("track_") or pid == "schedule_demo"]:
        providers_cfg.pop(gone, None)
    (cfg.get("general") or {}).pop("track_ttl", None)

    # catalog metadata never belonged in the stored config
    for entry in providers_cfg.values():
        if isinstance(entry, dict):
            for junk in ("label", "hint", "capability", "requires_key", "fields"):
                entry.pop(junk, None)

    providers_cfg.pop("schedule_vf_mcp", None)

    general = cfg.get("general") or {}
    watched = general.get("watch_airlines")
    if isinstance(watched, list):
        codes = {str(x).strip().upper() for x in watched}
        general["watch_airlines"] = sorted(c for c in codes if re.fullmatch(r"[A-Z0-9]{2}", c))
    cfg["general"] = general

    fr24 = providers_cfg.get("schedule_fr24")
    if isinstance(fr24, dict):
        fr24.pop("browser", None)
        base = (fr24.get("base_url") or "").strip()
        if not base or "fr24api.flightradar24.com" in base or "/common/v1/" not in base:
            fr24["base_url"] = FR24_FEED_BASE
        fr24.pop("api_key", None)
        fr24.pop("limit", None)
        if not (fr24.get("proxy") or "").strip():
            fr24["proxy"] = FR24_DEFAULT_PROXY
        if int(fr24.get("pages") or 2) < 4:
            # a full day at a hub needs ~4 pages of 100; 2 silently truncated
            fr24["pages"] = 4
        fr24.setdefault("pages", 4)
    cfg["_meta"] = {"version": CONFIG_VERSION}
    return True


def load() -> dict[str, Any]:
    global _cache
    with _lock:
        if _cache is not None:
            return _cache
        ensure_dirs()
        stored: dict[str, Any] = {}
        if CONFIG_PATH.exists():
            try:
                stored = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                stored = {}
        _cache = _apply_env(_deep_merge(DEFAULT_CONFIG, stored))
        # drop provider entries that no longer exist (removed / renamed sources)
        _cache["providers"] = {
            pid: value for pid, value in (_cache.get("providers") or {}).items()
            if pid in PROVIDER_CATALOG
        }
        if _migrate_stored(_cache, stored):
            tmp = CONFIG_PATH.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(_cache, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, CONFIG_PATH)
        return _cache


def save(patch: dict[str, Any]) -> dict[str, Any]:
    """Deep-merge `patch` into the stored config and persist it."""
    global _cache
    with _lock:
        cfg = _deep_merge(load(), patch or {})
        # 关注航司只接受两位 IATA 码；三字码/脏值一律丢弃
        general = cfg.get("general") or {}
        raw = general.get("watch_airlines") or []
        if isinstance(raw, list):
            codes = {str(x).strip().upper() for x in raw}
            general["watch_airlines"] = sorted(c for c in codes if re.fullmatch(r"[A-Z0-9]{2}", c))
        cfg["general"] = general
        ensure_dirs()
        tmp = CONFIG_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, CONFIG_PATH)
        _cache = cfg
        return cfg


def provider_cfg(provider_id: str) -> dict[str, Any]:
    return load()["providers"].get(provider_id, {})


def enabled_providers(capability: str) -> list[tuple[str, dict[str, Any]]]:
    items = [
        (pid, cfg)
        for pid, cfg in load()["providers"].items()
        if PROVIDER_CATALOG.get(pid, {}).get("capability") == capability and cfg.get("enabled")
    ]
    items.sort(key=lambda kv: kv[1].get("priority", 100))
    return items
