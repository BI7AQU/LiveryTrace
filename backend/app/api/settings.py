from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from .. import auth, config, db
from ..providers import registry

router = APIRouter(tags=["settings"])

MAP_PRESETS = [
    {
        "id": "osm",
        "label": "OpenStreetMap 标准图",
        "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attribution": "© OpenStreetMap contributors",
        "crs": "wgs84",
        "max_zoom": 19,
        "needs_key": False,
    },
    {
        "id": "carto",
        "label": "CARTO 淡色（标签清晰，适合画轨迹）",
        "url": "https://basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png",
        "attribution": "© OpenStreetMap contributors © CARTO",
        "crs": "wgs84",
        "max_zoom": 20,
        "needs_key": False,
    },
    {
        "id": "carto-dark",
        "label": "CARTO 深色",
        "url": "https://basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png",
        "attribution": "© OpenStreetMap contributors © CARTO",
        "crs": "wgs84",
        "max_zoom": 20,
        "needs_key": False,
    },
    {
        "id": "esri",
        "label": "Esri 卫星影像",
        "url": ("https://server.arcgisonline.com/ArcGIS/rest/services/"
                "World_Imagery/MapServer/tile/{z}/{y}/{x}"),
        "attribution": "Tiles © Esri",
        "crs": "wgs84",
        "max_zoom": 18,
        "needs_key": False,
    },
    {
        "id": "tianditu",
        "label": "天地图 矢量（国内合规推荐）",
        "url": ("https://t{s}.tianditu.gov.cn/vec_w/wmts?SERVICE=WMTS&REQUEST=GetTile"
                "&VERSION=1.0.0&LAYER=vec&STYLE=default&TILEMATRIXSET=w"
                "&FORMAT=tiles&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&tk={key}"),
        "attribution": "© 天地图",
        "crs": "wgs84",
        "max_zoom": 18,
        "needs_key": True,
        "key_field": "tianditu_key",
    },
    {
        "id": "amap",
        "label": "高德地图（国内合规，需纠偏）",
        "url": "https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}",
        "attribution": "© 高德地图",
        "crs": "gcj02",
        "max_zoom": 18,
        "needs_key": False,
    },
    {
        "id": "tencent",
        "label": "腾讯地图（国内合规，需纠偏）",
        "url": "https://rt{s}.map.gtimg.com/tile?z={z}&x={x}&y={-y}&type=vector&styleid=3",
        "attribution": "© 腾讯地图",
        "crs": "gcj02",
        "max_zoom": 18,
        "needs_key": False,
    },
]


SECRET_FIELDS = ("api_key", "client_secret", "secret_key", "secret",
                 "amap_key", "tencent_key", "tianditu_key")


def _masked(cfg: dict[str, Any]) -> dict[str, Any]:
    """Never hand real credentials to a read-only account."""
    import copy

    out = copy.deepcopy(cfg)
    for provider in (out.get("providers") or {}).values():
        for field in SECRET_FIELDS:
            if provider.get(field):
                provider[field] = "••••••"
    map_cfg = out.get("map") or {}
    for field in SECRET_FIELDS:
        if map_cfg.get(field):
            map_cfg[field] = "••••••"
    return out


@router.get("/settings")
async def get_settings(request: Request):
    cfg = config.load()
    user = auth.current_user(request)
    if auth.enabled() and not auth.is_admin(user):
        cfg = _masked(cfg)
    return {
        "config": cfg,
        "catalog": registry.catalog(),
        "map_presets": MAP_PRESETS,
        "data_dir": str(config.DATA_DIR),
    }


@router.put("/settings")
async def put_settings(body: dict[str, Any]):
    cfg = config.save(body)
    return {"ok": True, "config": cfg}


@router.post("/settings/test/{provider_id}")
async def test_provider(provider_id: str):
    if provider_id not in config.PROVIDER_CATALOG:
        raise HTTPException(404, f"未知数据源 {provider_id}")
    started = time.monotonic()
    try:
        result = await registry.get(provider_id).health()
    except Exception as exc:  # noqa: BLE001 - surfaced to the settings UI
        result = {"ok": False, "ms": int((time.monotonic() - started) * 1000),
                  "message": str(exc)[:300]}
    db.log_provider(provider_id, bool(result.get("ok")), int(result.get("ms") or 0),
                    result.get("message") or "")
    return result


@router.post("/settings/cache/clear")
async def clear_cache():
    n = db.cache_purge()
    return {"ok": True, "cleared": n}
