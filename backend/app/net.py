"""Upstream HTTP access.

No proxy layer: every request goes straight to the upstream host. That is a
deliberate decision — the r.jina.ai reader that used to sit in front of
Flightradar24 was slow, rate limited and silently mangled payloads, which made
"the data is wrong" impossible to tell apart from "the reader broke it".

Several upstreams answer bot traffic with a Cloudflare challenge (HTTP 403 plus
``Cf-Mitigated: challenge``). That is detected here and surfaced as a readable
``ProviderError`` instead of a generic failure, so the API log and the settings
page can say *why* a source is dead.
"""
from __future__ import annotations

import asyncio
import json
import time
from contextvars import ContextVar
from typing import Any

import httpx

from . import config
from .errors import ProviderError

# Free-form label describing *why* an upstream call happened ("看板 PVG",
# "航迹 CA1883"), attached to every api_log row by the service layer.
_ctx: ContextVar[str] = ContextVar("lt_api_ctx", default="")


def set_context(text: str) -> None:
    _ctx.set((text or "")[:120])


def get_context() -> str:
    return _ctx.get()


def _log(provider: str, method: str, url: str, status: int, ok: bool, ms: int,
         size: int = 0, error: str = "") -> None:
    try:
        from . import db

        db.log_api(provider, method, url, status, ok, ms, size, get_context(), error)
    except Exception:  # noqa: BLE001 - telemetry must never break a fetch
        pass


def _short(url: str) -> str:
    return url if len(url) <= 300 else url[:297] + "..."


BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
APP_UA = "LiveryTrace/0.1 (+https://github.com/liverytrace)"

_CHALLENGE_MARKERS = ("just a moment", "cf-mitigated", "attention required",
                      "challenges.cloudflare.com", "enable javascript and cookies")


def _client(timeout: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout, connect=8.0),
        follow_redirects=False,
        # HTTP_PROXY in the environment must never silently reroute upstream
        # traffic: "direct" is the whole point of this layer.
        trust_env=config.allow_env_proxy(),
        headers={"User-Agent": BROWSER_UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"},
    )


def _via_proxy(proxy: str, url: str) -> str:
    """Wrap a target for a relay.

    Supports ``https://r.jina.ai/`` (prefix) and ``https://relay/?url={url}``.
    """
    if "{url}" in proxy:
        return proxy.replace("{url}", url)
    return proxy.rstrip("/") + "/" + url.replace("[", "%5B").replace("]", "%5D")


def _challenged(resp: httpx.Response) -> bool:
    if (resp.headers.get("cf-mitigated") or "").lower() == "challenge":
        return True
    if resp.status_code not in (403, 503):
        return False
    head = resp.text[:4000].lower()
    return any(marker in head for marker in _CHALLENGE_MARKERS)


def _blocked_error(provider: str, resp: httpx.Response) -> ProviderError:
    return ProviderError(
        provider,
        "Cloudflare 拦截（403 challenge）：该站点不允许服务器直连，"
        "需要换用开放接口或自备可直连的网络出口",
        403,
    )


async def get_text(
    url: str,
    *,
    provider: str,
    timeout: float = 30,
    retries: int = 3,
    accept: str = "text",
    headers: dict[str, str] | None = None,
    proxy: str = "",
) -> str:
    """Fetch a URL as text with backoff.

    A 200 body that fails `_looks_ok` counts as a failure: some upstreams answer
    with an HTML page instead of JSON, and that should surface as an error.
    """
    target = _via_proxy(proxy, url) if proxy else url
    req_headers = {"User-Agent": APP_UA}
    if headers:
        req_headers.update(headers)
    last: Exception | None = None
    for attempt in range(retries):
        if attempt:
            await asyncio.sleep(2.0 * attempt)
        started = time.monotonic()
        try:
            async with _client(timeout) as client:
                resp = await client.get(target, headers=req_headers)
            ms = int((time.monotonic() - started) * 1000)
            if _challenged(resp):
                last = _blocked_error(provider, resp)
                _log(provider, "GET", _short(target), resp.status_code, False, ms,
                     len(resp.content), str(last))
                break  # retrying a challenge only burns the timeout budget
            if resp.status_code != 200:
                last = ProviderError(
                    provider, f"HTTP {resp.status_code}: {resp.text[:160]}", resp.status_code
                )
                _log(provider, "GET", _short(target), resp.status_code, False, ms,
                     len(resp.content), str(last))
                continue
            body = resp.text
            if not _looks_ok(body, accept):
                last = ProviderError(provider, f"unexpected body: {body[:120]!r}", 200)
                _log(provider, "GET", _short(target), 200, False, ms, len(resp.content),
                     str(last))
                continue
            _log(provider, "GET", _short(target), 200, True, ms, len(resp.content))
            return body
        except httpx.HTTPError as exc:
            ms = int((time.monotonic() - started) * 1000)
            last = ProviderError(provider, f"{type(exc).__name__}: {exc}")
            _log(provider, "GET", _short(url), 0, False, ms, 0, str(last))
    raise last or ProviderError(provider, "fetch failed")


_FAILED = object()


def _strip_fence(text: str) -> str:
    fence = text.find("```")
    if fence < 0:
        return text
    body = text[fence + 3:]
    if body[:4].lower() == "json":
        body = body[4:]
    end = body.find("```")
    return body[:end].strip() if end >= 0 else body.strip()


def extract_json(text: str) -> Any:
    """Parse JSON out of raw text, tolerating relay preambles.

    Reader proxies prepend ``Title:`` / ``URL Source:`` lines, and that echoed
    URL can itself contain brackets (``plugin[]=schedule``). Taking the *first*
    bracket therefore yields an empty list — we decode every candidate and keep
    the biggest one, which is always the actual payload.
    """
    body = (text or "").lstrip("\ufeff \r\n")
    if not body:
        return _FAILED
    for candidate in (body, _strip_fence(body)):
        try:
            return json.loads(candidate)
        except ValueError:
            pass

    decoder = json.JSONDecoder()
    best: Any = _FAILED
    best_size = -1
    for index, char in enumerate(body):
        if char not in "{[":
            continue
        try:
            obj, end = decoder.raw_decode(body, index)
        except ValueError:
            continue
        if not isinstance(obj, (dict, list)):
            continue
        # the outermost object always spans more text than its children, so
        # span length beats key count (a nested {"request":...} must not win)
        size = end * 10 + (1 if isinstance(obj, dict) else 0)
        if size > best_size:
            best, best_size = obj, size
    return best


def _parse_json(text: str) -> Any:
    return extract_json(text)


def _looks_ok(body: str, accept: str) -> bool:
    text = body.strip()
    if len(text) < 20:
        return False
    if accept == "json":
        starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
        return bool(starts) and len(text) - min(starts) > 20
    return True


async def get_json(
    url: str,
    *,
    provider: str,
    timeout: float = 30,
    retries: int = 3,
    headers: dict[str, str] | None = None,
    proxy: str = "",
) -> Any:
    body = await get_text(
        url, provider=provider, timeout=timeout, retries=retries,
        accept="json", headers=headers, proxy=proxy,
    )
    parsed = _parse_json(body)
    if parsed is _FAILED:
        raise ProviderError(provider, f"not JSON: {body[:120]!r}")
    return parsed


async def get_bytes(
    url: str,
    *,
    provider: str,
    timeout: float = 30,
    headers: dict[str, str] | None = None,
    retries: int = 2,
) -> bytes:
    req_headers = {"User-Agent": BROWSER_UA}
    if headers:
        req_headers.update(headers)
    last: Exception | None = None
    for attempt in range(retries):
        if attempt:
            await asyncio.sleep(1.5 * attempt)
        started = time.monotonic()
        try:
            async with _client(timeout) as client:
                resp = await client.get(url, headers=req_headers)
            ms = int((time.monotonic() - started) * 1000)
            if _challenged(resp):
                last = _blocked_error(provider, resp)
                _log(provider, "GET", _short(url), resp.status_code, False, ms,
                     len(resp.content), str(last))
                break
            if resp.status_code != 200:
                last = ProviderError(provider, f"HTTP {resp.status_code}", resp.status_code)
                _log(provider, "GET", _short(url), resp.status_code, False, ms,
                     len(resp.content), str(last))
                continue
            _log(provider, "GET", _short(url), 200, True, ms, len(resp.content))
            return resp.content
        except httpx.HTTPError as exc:
            ms = int((time.monotonic() - started) * 1000)
            last = ProviderError(provider, f"{type(exc).__name__}: {exc}")
            _log(provider, "GET", _short(url), 0, False, ms, 0, str(last))
    raise last or ProviderError(provider, "fetch failed")


async def post_json(
    url: str,
    payload: dict[str, Any],
    *,
    provider: str,
    timeout: float = 30,
    retries: int = 2,
    headers: dict[str, str] | None = None,
) -> Any:
    """POST JSON with the same retry/telemetry behaviour as get_json.

    The request body is never written to the API log: token endpoints carry
    client credentials in it.
    """
    body = json.dumps(payload, ensure_ascii=False)
    req_headers = {"User-Agent": APP_UA, "Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    last: Exception | None = None
    for attempt in range(retries):
        if attempt:
            await asyncio.sleep(1.5 * attempt)
        started = time.monotonic()
        try:
            async with _client(timeout) as client:
                resp = await client.post(url, content=body.encode("utf-8"),
                                         headers=req_headers)
            ms = int((time.monotonic() - started) * 1000)
            if _challenged(resp):
                last = _blocked_error(provider, resp)
                _log(provider, "POST", _short(url), resp.status_code, False, ms,
                     len(resp.content), str(last))
                break
            if resp.status_code != 200:
                last = ProviderError(
                    provider, f"HTTP {resp.status_code}: {resp.text[:160]}",
                    resp.status_code,
                )
                _log(provider, "POST", _short(url), resp.status_code, False, ms,
                     len(resp.content), str(last))
                continue
            text = resp.text
            if not _looks_ok(text, "json"):
                last = ProviderError(provider, f"unexpected body: {text[:120]!r}", 200)
                _log(provider, "POST", _short(url), 200, False, ms, len(resp.content),
                     str(last))
                continue
            _log(provider, "POST", _short(url), 200, True, ms, len(resp.content))
            parsed = _parse_json(text)
            if parsed is _FAILED:
                raise ProviderError(provider, f"not JSON: {text[:120]!r}")
            return parsed
        except httpx.HTTPError as exc:
            ms = int((time.monotonic() - started) * 1000)
            last = ProviderError(provider, f"{type(exc).__name__}: {exc}")
            _log(provider, "POST", _short(url), 0, False, ms, 0, str(last))
    raise last or ProviderError(provider, "post failed")
