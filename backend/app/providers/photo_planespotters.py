"""Aircraft photos by registration (Planespotters public API).

Thumbnails are downloaded once and served from the container, so the board
renders even when the upstream API is slow or rate limited.
"""
from __future__ import annotations

import json
import time
from typing import Any

from .. import config, net
from .base import Provider


class PlanespottersPhoto(Provider):
    id = "photo_planespotters"
    capability = "photo"

    async def fetch(self, reg: str, limit: int = 3) -> dict[str, Any]:
        reg = (reg or "").upper().strip()
        if not reg:
            raise self._err("缺少注册号")
        cached = self._local(reg)
        if cached:
            return {"reg": reg, "photos": cached, "source": self.id, "cached": True}

        base = (self.cfg.get("base_url") or "").rstrip("/") + "/"
        payload = await net.get_json(base + reg, provider=self.id, timeout=self.timeout)
        out: list[dict[str, Any]] = []
        for ph in (payload.get("photos") or [])[:limit]:
            thumb = ((ph.get("thumbnail") or {}).get("src")
                     or (ph.get("thumbnail_large") or {}).get("src"))
            large = ((ph.get("thumbnail_large") or {}).get("src")
                     or (ph.get("thumbnail") or {}).get("src"))
            if not thumb:
                continue
            base_name = f"{reg}_{ph.get('id')}"
            thumb_name = f"{base_name}.jpg"
            large_name = f"{base_name}_l.jpg"
            ok = True
            for src, name in ((thumb, thumb_name), (large, large_name)):
                path = config.PHOTO_DIR / name
                if path.exists():
                    continue
                try:
                    body = await net.get_bytes(src, provider=self.id, timeout=self.timeout)
                except Exception:  # noqa: BLE001 - one bad photo shouldn't fail the reg
                    ok = False
                    break
                if len(body) > 1200:
                    path.write_bytes(body)
            if not ok or not (config.PHOTO_DIR / thumb_name).exists():
                continue
            out.append({
                "file": f"/api/photo/file/{thumb_name}",
                "large": (f"/api/photo/file/{large_name}"
                          if (config.PHOTO_DIR / large_name).exists()
                          else f"/api/photo/file/{thumb_name}"),
                "photographer": (ph.get("photographer") or "").strip(),
                "link": ph.get("link") or "",
                "source": "planespotters",
            })
        (config.PHOTO_DIR / f"{reg}.json").write_text(
            json.dumps(out, ensure_ascii=False), encoding="utf-8")
        return {"reg": reg, "photos": out, "source": self.id, "cached": False}

    def _local(self, reg: str) -> list[dict]:
        meta = config.PHOTO_DIR / f"{reg}.json"
        if not meta.exists():
            return []
        try:
            photos = json.loads(meta.read_text(encoding="utf-8"))
        except ValueError:
            return []
        alive = [p for p in photos if (config.PHOTO_DIR / p["file"].rsplit("/", 1)[-1]).exists()]
        return alive

    async def health(self) -> dict[str, Any]:
        started = time.monotonic()
        base = (self.cfg.get("base_url") or "").rstrip("/") + "/"
        payload = await net.get_json(base + "B-2006", provider=self.id,
                                     timeout=min(self.timeout, 20), retries=2)
        n = len(payload.get("photos") or [])
        return {"ok": True, "ms": int((time.monotonic() - started) * 1000),
                "message": f"B-2006 命中 {n} 张"}
