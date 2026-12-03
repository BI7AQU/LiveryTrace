"""Minimal MCP (Model Context Protocol) client for streamable HTTP.

Variflight's ``ai.variflight.com`` endpoints speak JSON-RPC 2.0 over HTTP and
answer either ``application/json`` or ``text/event-stream``. We only need
``initialize`` / ``tools/list`` / ``tools/call``, so this is a deliberately
small implementation instead of pulling in a full SDK.

Every call is written to the API log (method, status, duration) so the log page
can show whether a failure was auth, quota or upstream.
"""
from __future__ import annotations

import json
import time
from typing import Any

import httpx

from .. import config, net
from ..errors import ProviderError

PROTOCOL_VERSION = "2025-03-26"


class MCPError(ProviderError):
    pass


def _rows_from_sse(text: str) -> list[dict]:
    """Parse an SSE body into the JSON-RPC messages it carries."""
    out: list[dict] = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        data = "\n".join(
            line[5:].strip() for line in block.strip().split("\n")
            if line.startswith("data:")
        )
        if not data:
            continue
        try:
            out.append(json.loads(data))
        except ValueError:
            continue
    return out


class MCPClient:
    def __init__(self, url: str, api_key: str, *, provider: str,
                 timeout: float = 30, client_name: str = "LiveryTrace"):
        self.url = url.rstrip("/")
        self.api_key = api_key
        self.provider = provider
        self.timeout = timeout
        self.client_name = client_name
        self.session_id = ""
        self._ready = False
        self._seq = 0

    # ------------------------------------------------------------ transport
    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
        }
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        return headers

    async def _post(self, payload: dict) -> dict:
        started = time.monotonic()
        ok, status, size, error = False, 0, 0, ""
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout, connect=8.0),
                headers={"User-Agent": net.APP_UA},
                trust_env=config.allow_env_proxy(),
            ) as client:
                resp = await client.post(
                    self.url, content=json.dumps(payload).encode("utf-8"),
                    headers=self._headers(),
                )
            status, size = resp.status_code, len(resp.content)
            sid = resp.headers.get("mcp-session-id")
            if sid:
                self.session_id = sid
            if resp.status_code in (401, 403):
                raise MCPError(
                    self.provider,
                    f"HTTP {resp.status_code}：API Key 无效或余额不足（{resp.text[:160]}）",
                    resp.status_code,
                )
            if resp.status_code >= 400:
                raise MCPError(
                    self.provider, f"HTTP {resp.status_code}: {resp.text[:200]}",
                    resp.status_code,
                )
            body = resp.text or ""
            messages = _rows_from_sse(body) if body.lstrip().startswith(("event:", "data:")) else []
            if not messages:
                try:
                    messages = [json.loads(body)]
                except ValueError as exc:
                    raise MCPError(self.provider, f"响应不是 JSON：{body[:160]!r}") from exc
            for message in messages:
                if message.get("id") != payload.get("id"):
                    continue
                if message.get("error"):
                    err = message["error"]
                    raise MCPError(self.provider, f"{err.get('code')}: {err.get('message')}")
                ok = True
                return message.get("result") or {}
            raise MCPError(self.provider, f"没有匹配的 JSON-RPC 响应：{body[:160]!r}")
        except httpx.HTTPError as exc:
            error = f"{type(exc).__name__}: {exc}"
            raise MCPError(self.provider, error) from exc
        finally:
            ms = int((time.monotonic() - started) * 1000)
            try:
                from .. import db

                db.log_api(self.provider, "POST", self.url[:300], status, ok, ms, size,
                           net.get_context(), error)
            except Exception:  # noqa: BLE001 - telemetry must not break the call
                pass

    async def _rpc(self, method: str, params: dict | None = None) -> dict:
        self._seq += 1
        return await self._post({
            "jsonrpc": "2.0", "id": self._seq, "method": method, "params": params or {},
        })

    async def ensure_ready(self) -> None:
        if self._ready:
            return
        await self._rpc("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": self.client_name, "version": "0.1"},
        })
        # fire-and-forget handshake notification; some servers require it
        try:
            await self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except Exception:  # noqa: BLE001 - optional by spec
            pass
        self._ready = True

    # ---------------------------------------------------------------- tools
    async def list_tools(self) -> list[dict]:
        await self.ensure_ready()
        result = await self._rpc("tools/list")
        return result.get("tools") or []

    async def call_tool(self, name: str, arguments: dict) -> tuple[str, Any]:
        """Return ``(text, structured_or_None)`` for one tool call."""
        await self.ensure_ready()
        result = await self._rpc("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            texts = [c.get("text", "") for c in result.get("content") or []]
            raise MCPError(self.provider, "；".join(texts)[:300] or "工具返回错误")
        structured = result.get("structuredContent")
        texts = [
            c.get("text", "") for c in result.get("content") or []
            if c.get("type") in ("text", None)
        ]
        return "\n".join(texts), structured
