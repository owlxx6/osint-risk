"""Accès HTTP des outils MCP, soumis aux modes live / record / replay."""

import base64
from dataclasses import dataclass
from typing import Any

import httpx

from osint.replay import ReplayStore


@dataclass
class HttpResponse:
    status: int
    content_type: str
    body: bytes


class Fetcher:
    def __init__(self, store: ReplayStore, user_agent: str, timeout_s: float = 20.0) -> None:
        self.store = store
        self._client = httpx.AsyncClient(
            headers={"User-Agent": user_agent}, timeout=timeout_s, follow_redirects=True
        )

    async def get(self, url: str, params: dict[str, str] | None = None) -> HttpResponse:
        async def call() -> dict[str, Any]:
            response = await self._client.get(url, params=params)
            response.raise_for_status()
            return {
                "status": response.status_code,
                "content_type": response.headers.get("content-type", ""),
                "body_b64": base64.b64encode(response.content).decode(),
            }

        data = await self.store.through("http", {"url": url, "params": params or {}}, call)
        return HttpResponse(
            status=data["status"],
            content_type=data["content_type"],
            body=base64.b64decode(data["body_b64"]),
        )

    async def aclose(self) -> None:
        await self._client.aclose()
