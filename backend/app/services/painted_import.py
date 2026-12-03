"""Copy the crawled painted-aircraft catalogue into the local livery registry.

The registry (SQLite ``liveries``) is what the board uses to decide
"confirmed painted aircraft", so this is the step that turns the catalogue into
prediction power. Rows already curated locally are never overwritten: the import
only fills fields that are still empty and appends a provenance note.

Run from the UI (``POST /api/painted/import-to-liveries``) or the shell::

    python -m app.services.painted_import
"""
from __future__ import annotations

import time

from .. import db
from . import painted, painted_crawl


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def plan() -> dict:
    """Dry run: what the import would add / touch, without writing."""
    items = painted_crawl.read_cache().get("items") or []
    if not items:
        raise ValueError("还没有抓取名录，先执行「同步官网名录」")
    existing = {painted.normalize(r["reg"]): r for r in db.liveries_all()}
    to_add, to_fill, untouched = [], [], 0
    for item in items:
        reg = painted.normalize(item.get("reg") or "")
        if not reg:
            continue
        current = existing.get(reg)
        if not current:
            to_add.append(item)
            continue
        needs = (not current.get("livery")) or (not current.get("airline"))
        if needs:
            to_fill.append(item)          # in the catalogue but local row is thinner
        else:
            untouched += 1
    return {
        "source_items": len(items),
        "add": len(to_add),
        "missing_fields": len(to_fill),
        "complete": untouched,
        "total_after": len(existing) + len(to_add),
        "note": "missing_fields 只是说这些本地记录还缺航司/涂装名，抓取源本身也没有，导入不会凭空补齐。",
    }


def import_all() -> dict:
    """Upsert every crawled aircraft, preserving richer local rows."""
    items = painted_crawl.read_cache().get("items") or []
    if not items:
        raise ValueError("还没有抓取名录，先执行「同步官网名录」")
    existing = {painted.normalize(r["reg"]): r for r in db.liveries_all()}
    stamp = _today()
    added = filled = skipped = 0
    for item in items:
        norm = painted.normalize(item.get("reg") or "")
        if not norm:
            continue
        reg = (item.get("reg") or "").strip().upper()
        paint = (item.get("paint_name") or item.get("name") or "").strip()
        airline = (item.get("airline") or "").strip()
        current = existing.get(norm)
        if current:
            livery = current.get("livery") or paint or "特殊涂装"
            row_airline = current.get("airline") or airline
            notes = current.get("notes") or f"飞常准彩绘机图库 · 同步于 {stamp}"
            unchanged = (
                (current.get("livery") or "") == livery
                and (current.get("airline") or "") == row_airline
                and (current.get("notes") or "") == notes
            )
            if unchanged:
                skipped += 1
                continue
            db.livery_upsert({
                "reg": current["reg"],
                "airline": row_airline,
                "aircraft": current.get("aircraft") or "",
                "livery": livery,
                "notes": notes,
                "verified": current.get("verified") or 0,
                "updated": current.get("updated") or stamp,
            })
            filled += 1
            continue
        db.livery_upsert({
            "reg": reg,
            "airline": airline,
            "aircraft": "",
            "livery": paint or "特殊涂装",
            "notes": f"飞常准彩绘机图库抓取 · {stamp}",
            "verified": 0,
            "updated": stamp,
        })
        added += 1
    total = len(db.liveries_all())
    return {
        "ok": True,
        "source_items": len(items),
        "added": added,
        "filled": filled,
        "skipped": skipped,
        "total": total,
        "note": (
            "已把抓取到的彩绘机写入本地涂装库：缺航司/涂装名的补齐，"
            "已有更完整记录的保持原样（不覆盖你核实过的内容）。"
        ),
    }


def main() -> None:  # pragma: no cover - CLI helper
    preview = plan()
    print(f"待导入 {preview['source_items']} 条：新增 {preview['add']}、"
          f"字段不全 {preview['missing_fields']}、已完整 {preview['complete']}")
    result = import_all()
    print(f"完成：新增 {result['added']}，补齐 {result['filled']}，无需改动 {result['skipped']}，"
          f"涂装库共 {result['total']} 条")


if __name__ == "__main__":  # pragma: no cover
    main()
