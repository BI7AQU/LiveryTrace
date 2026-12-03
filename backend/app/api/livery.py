from __future__ import annotations

import json
import re
import time

from fastapi import APIRouter, HTTPException, Query, Response

from .. import db, net
from ..providers import registry
from ..providers.base import Provider

router = APIRouter(tags=["livery"])

_EXPORT_FIELDS = ("reg", "airline", "aircraft", "livery", "notes", "verified", "updated")
_REG_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,11}$")


@router.get("/liveries")
async def list_liveries(q: str = ""):
    rows = db.liveries_all(q)
    return {"count": len(rows), "liveries": rows}


@router.get("/liveries/export")
async def export_liveries():
    rows = db.liveries_all()
    payload = {
        "app": "LiveryTrace",
        "kind": "livery-registry",
        "version": 1,
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "count": len(rows),
        "fields": list(_EXPORT_FIELDS),
        "items": [{k: r.get(k) for k in _EXPORT_FIELDS} for r in rows],
    }
    body = json.dumps(payload, ensure_ascii=False, indent=1)
    name = f"liverytrace-liveries-{time.strftime('%Y%m%d')}.json"
    return Response(
        content=body,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _clean_item(raw: dict, index: int) -> tuple[dict | None, str]:
    if not isinstance(raw, dict):
        return None, f"第 {index} 项不是对象"
    reg = re.sub(r"\s+", "", str(raw.get("reg") or "")).upper()
    if not reg:
        return None, f"第 {index} 项缺少 reg"
    if not _REG_RE.match(reg):
        return None, f"第 {index} 项注册号格式可疑：{reg}"
    item = {"reg": reg}
    for field, limit in (("airline", 80), ("aircraft", 80), ("livery", 120), ("notes", 500)):
        item[field] = str(raw.get(field) or "").strip()[:limit]
    verified = raw.get("verified")
    item["verified"] = 1 if verified in (1, "1", True, "true", "yes") else 0
    if not (item["airline"] or item["aircraft"] or item["livery"] or item["notes"]):
        return None, f"{reg} 没有任何涂装信息，已跳过"
    return item, ""


@router.post("/liveries/import")
async def import_liveries(body: dict):
    """Import a JSON registry. ``mode=replace`` wipes the table first."""
    raw_items = body.get("items")
    if raw_items is None:
        raw_items = body.get("liveries")
    if raw_items is None and isinstance(body.get("data"), list):
        raw_items = body["data"]
    if not isinstance(raw_items, list):
        raise HTTPException(400, "JSON 里没有 items 数组")
    if len(raw_items) > 20000:
        raise HTTPException(400, "一次最多导入 20000 条")
    mode = (body.get("mode") or "merge").lower()
    if mode not in ("merge", "replace"):
        raise HTTPException(400, "mode 只能是 merge 或 replace")
    dry_run = bool(body.get("dry_run"))

    cleaned: dict[str, dict] = {}
    errors: list[str] = []
    duplicates = 0
    for index, raw in enumerate(raw_items, start=1):
        item, err = _clean_item(raw, index)
        if err:
            errors.append(err)
            continue
        if item["reg"] in cleaned:
            duplicates += 1
        cleaned[item["reg"]] = item

    existing = {r["reg"] for r in db.liveries_all()}
    added = [reg for reg in cleaned if reg not in existing]
    updated = [reg for reg in cleaned if reg in existing]
    removed = len(existing) if mode == "replace" and not dry_run else 0

    if not dry_run:
        if mode == "replace":
            for reg in existing:
                db.livery_delete(reg)
        for item in cleaned.values():
            db.livery_upsert(item)

    return {
        "ok": True,
        "dry_run": dry_run,
        "mode": mode,
        "received": len(raw_items),
        "imported": len(cleaned),
        "added": len(added),
        "updated": len(updated),
        "removed": removed,
        "duplicates": duplicates,
        "skipped": len(errors),
        "errors": errors[:20],
        "total": len(db.liveries_all()),
    }


@router.post("/liveries")
async def upsert_livery(body: dict):
    try:
        row = db.livery_upsert(body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"ok": True, "livery": row}


@router.delete("/liveries/{reg}")
async def delete_livery(reg: str):
    if not db.livery_delete(reg):
        raise HTTPException(404, f"涂装库中没有 {reg}")
    return {"ok": True}


@router.get("/photo")
async def photo(reg: str = Query(..., min_length=2)):
    """Photos for a registration, from Planespotters."""
    reg = reg.upper().strip()
    remote: list[dict] = []
    error = ""
    provider: Provider = registry.get("photo_planespotters")
    net.set_context(f"照片 {reg}")
    try:
        result = await provider.fetch(reg)
        remote = result.get("photos") or []
        for item in remote:
            item.setdefault("source", "planespotters")
            item["large"] = item.get("large") or item.get("file")
    except Exception as exc:  # noqa: BLE001 - photo lookup is best effort
        error = str(exc)[:200]

    return {
        "reg": reg,
        "photos": remote,
        "source": "planespotters" if remote else "none",
        "error": "" if remote else error,
    }
