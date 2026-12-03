"""Crawl the painted-aircraft catalogue from Variflight's public case page.

The case page (``cmcp.variflight.com/cases/painted-aircraft/``) is a Next.js
shell: the aircraft list is not in the HTML, it lives in the downloadable
"HTML + 提示词" package the page itself offers
(``/implementation-cases/painted-aircraft/gallery-recreate.zip``). That zip
contains a single self-contained ``index.html`` whose ``const POOL = [...]``
array is the catalogue: registration, image link, display name.

This module fetches that package, parses the array, and writes a normalised
cache to ``$LT_DATA_DIR/painted_crawl.json``. The cached layer only ever
carries what the source actually published — registration, name, airline
(inferred from the name prefix), image link. No age, no flight legs.

Run it from the UI (``POST /api/painted/refresh``) or straight from the shell::

    python -m app.services.painted_crawl
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import re
import time
import zipfile
from typing import Any

from .. import config, net

PROVIDER = "variflight_gallery"
CASE_PAGE = "https://cmcp.variflight.com/cases/painted-aircraft/"
PACKAGE_URL = (
    "https://cmcp.variflight.com/implementation-cases/"
    "painted-aircraft/gallery-recreate.zip"
)
SOURCE_LABEL = "飞常准彩绘机图库（cmcp.variflight.com）"
CACHE_PATH = config.DATA_DIR / "painted_crawl.json"

# Airline names that appear as a "航司-彩绘名" prefix, longest first so that
# 中国国际航空 wins over 国航 and 中国东方航空 over 东方航空.
_AIRLINE_PREFIXES = [
    "中国国际航空", "中国东方航空", "中国南方航空", "中国联合航空", "中国货运航空",
    "中国邮政航空", "中国国际货运航空", "中华航空", "长荣航空", "国泰航空", "香港航空",
    "香港快运", "澳门航空", "海南航空", "首都航空", "天津航空", "祥鹏航空", "西部航空",
    "金鹏航空", "乌鲁木齐航空", "北部湾航空", "桂林航空", "长安航空", "福州航空",
    "四川航空", "成都航空", "重庆航空", "云南祥鹏航空", "西藏航空", "多彩贵州航空",
    "东方航空", "南方航空", "国际航空", "山东航空", "厦门航空", "深圳航空", "上海航空",
    "吉祥航空", "春秋航空", "奥凯航空", "河北航空", "瑞丽航空", "青岛航空", "龙江航空",
    "东海航空", "湖南航空", "苏南瑞丽航空", "江西航空", "幸福航空", "华夏航空",
    "顺丰航空", "圆通航空", "京东航空", "中州航空", "龙浩航空", "金鹏航空",
    "国航", "东航", "南航", "海航", "川航", "厦航", "深航", "山航", "上航", "吉祥",
    "Air China", "China Eastern", "China Southern", "Cathay Pacific", "EVA Air",
    "China Airlines", "Hainan Airlines", "Sichuan Airlines", "Xiamen Air",
    "Shenzhen Airlines", "Shandong Airlines", "Spring Airlines", "Juneyao Air",
    "Lufthansa", "ANA", "JAL", "Japan Airlines", "Korean Air", "Asiana Airlines",
    "Singapore Airlines", "Thai Airways", "Malaysia Airlines", "Vietnam Airlines",
    "Emirates", "Qatar Airways", "Etihad Airways", "Turkish Airlines",
    "AirAsia", "亚洲航空", "马来西亚航空", "新加坡航空", "泰国航空", "全日空",
    "日本航空", "大韩航空", "韩亚航空", "阿联酋航空", "卡塔尔航空", "汉莎航空",
]

_DASHES = "-－—–―_/／"
_REG_LIKE = re.compile(r"^[A-Z0-9]{2,8}-?[A-Z0-9]{0,6}$")


def normalize(reg: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (reg or "").upper())


def prettify_reg(reg: str) -> str:
    """``B6071`` -> ``B-6071``; leaves Taiwan/HK/Macao style ``B12345`` alone."""
    raw = normalize(reg)
    if len(raw) == 5 and raw[0] == "B" and raw[1] != "0":
        return raw[0] + "-" + raw[1:]
    if re.fullmatch(r"N\d{3}[A-Z]{2}", raw):
        return "N" + raw[1:4] + raw[4:]
    return raw


def split_name(name: str) -> tuple[str, str]:
    """Split ``"中国国际航空-锦礼号"`` into ``("中国国际航空", "锦礼号")``.

    Anything that does not clearly start with an airline is left as a paint
    name only — the caller reports the airline as missing rather than guessing.
    """
    text = re.sub(r"\s+", " ", (name or "").strip())
    if not text:
        return "", ""
    head, sep, tail = text.partition(next((d for d in _DASHES if d in text), "\0"))
    if sep and tail.strip():
        left = head.strip()
        # "B8700 -鼎植口腔彩绘机": the left side is a registration, not an airline
        if left and not _REG_LIKE.match(left.upper()):
            for airline in _AIRLINE_PREFIXES:
                if left == airline or left.startswith(airline):
                    return airline, tail.strip()
            if re.search(r"(航空|航|Airlines?|Airways?|Air Line)", left):
                return left, tail.strip()
        if left.upper() == normalize(text.split(sep)[0]):
            return "", tail.strip()
    for airline in _AIRLINE_PREFIXES:
        if text.startswith(airline) and len(text) > len(airline) + 1:
            return airline, text[len(airline):].lstrip(_DASHES + " ").strip()
    return "", text


def parse_pool(html: str) -> list[dict[str, str]]:
    """Extract the ``const POOL`` array from the gallery HTML."""
    match = re.search(r"const\s+POOL\s*=\s*(\[.*?\])\s*;", html, re.S)
    if not match:
        match = re.search(r"POOL\s*=\s*(\[\s*\{.*?\}\s*\])", html, re.S)
    if not match:
        raise ValueError("页面里没有找到 POOL 数据块")
    raw = json.loads(match.group(1))
    if not isinstance(raw, list):
        raise ValueError("POOL 不是数组")
    return [row for row in raw if isinstance(row, dict) and row.get("r")]


def normalise_rows(pool: list[dict[str, str]], source_url: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in pool:
        reg = normalize(row.get("r") or "")
        if not reg or reg in seen:
            continue
        seen.add(reg)
        name = re.sub(r"\s+", " ", (row.get("n") or "").strip())
        airline, paint = split_name(name)
        image = (row.get("u") or "").strip()
        out.append({
            "reg": prettify_reg(reg),
            "name": name or paint or "特殊涂装",
            "paint_name": paint or name or "特殊涂装",
            "airline": airline,
            "image_url": image,
            "image_source": SOURCE_LABEL if image else "",
            "source_url": source_url,
        })
    return out


def _extract_html(blob: bytes) -> tuple[str, str]:
    """Return ``(html, kind)`` from either a zip package or a raw page."""
    if blob[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(blob)) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith((".html", ".htm"))]
            if not names:
                raise ValueError("资源包内没有 HTML 文件")
            names.sort(key=lambda n: (0 if n.lower().endswith("index.html") else 1, len(n)))
            return zf.read(names[0]).decode("utf-8", "replace"), "package"
    return blob.decode("utf-8", "replace"), "page"


async def fetch_pool() -> tuple[list[dict[str, str]], str, str]:
    """Download the catalogue. Returns ``(pool, kind, url)``."""
    if config.DATA_DIR.joinpath("_offline").exists():  # pragma: no cover - manual switch
        raise RuntimeError("已设置离线标记，跳过抓取")
    try:
        blob = await net.get_bytes(PACKAGE_URL, provider=PROVIDER, timeout=45)
        html, kind = _extract_html(blob)
        return parse_pool(html), kind, PACKAGE_URL
    except Exception as exc:  # noqa: BLE001 - fall back to the page itself
        net.set_context("彩绘名录 资源包失败，改用页面")
        html = await net.get_text(CASE_PAGE, provider=PROVIDER, timeout=35, retries=2)
        return parse_pool(html), "page", CASE_PAGE


def read_cache() -> dict[str, Any]:
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _diff(new_items: list[dict], old_items: list[dict],
          seed_regs: set[str] | None = None) -> dict[str, Any]:
    old = {normalize(i.get("reg") or ""): i for i in old_items}
    new = {normalize(i["reg"]): i for i in new_items}
    added = sorted(new[k]["reg"] for k in new.keys() - old.keys())
    # A registration the crawl no longer lists is only "gone" if no other layer
    # (the shipped seed) still provides it.
    removed = sorted(
        old[k]["reg"] for k in old.keys() - new.keys()
        if not seed_regs or k not in seed_regs
    )
    renamed, reimaged = [], []
    for key in new.keys() & old.keys():
        if (old[key].get("name") or "") != (new[key].get("name") or ""):
            renamed.append({
                "reg": new[key]["reg"],
                "from": old[key].get("name") or "",
                "to": new[key].get("name") or "",
            })
        if (old[key].get("image_url") or "") != (new[key].get("image_url") or ""):
            reimaged.append(new[key]["reg"])
    return {
        "added": added,
        "removed": removed,
        "renamed": renamed,
        "reimaged": reimaged,
        "unchanged": len(new.keys() & old.keys()) - len(renamed) - len(reimaged),
    }


def _seed_items() -> list[dict[str, Any]]:
    """The shipped seed, used as the diff baseline on the very first crawl."""
    try:
        seed = json.loads(
            (config.STATIC_DATA_DIR / "painted.seed.json").read_text(encoding="utf-8")
        )
        return seed.get("items") or []
    except (OSError, ValueError):
        return []


def write_cache(items: list[dict[str, Any]], *, kind: str, url: str,
                previous: dict[str, Any] | None = None) -> dict[str, Any]:
    previous = previous if previous is not None else read_cache()
    seed_items = _seed_items()
    seed_regs = {normalize(i.get("reg") or "") for i in seed_items}
    if previous.get("items"):
        old_items, baseline = previous["items"], "cache"
    else:
        old_items, baseline = seed_items, "seed"
    payload = {
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": url,
        "source_label": SOURCE_LABEL,
        "source_kind": kind,
        "count": len(items),
        "checksum": hashlib.sha1(
            json.dumps([i["reg"] for i in items], ensure_ascii=False).encode()
        ).hexdigest()[:16],
        "items": items,
        "diff": {**_diff(items, old_items, seed_regs), "baseline": baseline},
        "previous_fetched_at": previous.get("fetched_at") or "",
        "note": (
            "抓取自飞常准彩绘机案例页随包发布的 HTML 快照；只含注册号、涂装名、"
            "航司（按名称前缀解析）与外链图片，不含机龄与航班计划。"
        ),
    }
    config.ensure_dirs()
    CACHE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return payload


async def crawl() -> dict[str, Any]:
    """Fetch + parse + persist. Returns the cache payload (with ``diff``)."""
    net.set_context("彩绘名录 抓取 cmcp.variflight.com")
    pool, kind, url = await fetch_pool()
    items = normalise_rows(pool, CASE_PAGE)
    if not items:
        raise ValueError("解析结果为空，已放弃写入")
    return write_cache(items, kind=kind, url=url)


def cache_info() -> dict[str, Any]:
    data = read_cache()
    return {
        "present": bool(data.get("items")),
        "fetched_at": data.get("fetched_at") or "",
        "source": data.get("source") or "",
        "source_kind": data.get("source_kind") or "",
        "count": data.get("count") or len(data.get("items") or []),
        "checksum": data.get("checksum") or "",
        "diff": data.get("diff") or {},
        "path": str(CACHE_PATH),
    }


def main() -> None:  # pragma: no cover - CLI helper
    result = asyncio.run(crawl())
    diff = result["diff"]
    print(f"抓取完成：{result['count']} 条（{result['source_kind']}）→ {CACHE_PATH}")
    print(f"新增 {len(diff['added'])} · 更名 {len(diff['renamed'])} · "
          f"换图 {len(diff['reimaged'])} · 未变 {diff['unchanged']}")


if __name__ == "__main__":  # pragma: no cover
    main()
