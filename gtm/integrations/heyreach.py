"""HeyReach, only ever read from: a sender's connections and conversations (spec 31.12). Nothing here can send, and no call that could is added before go-live (spec 31.10)."""
from __future__ import annotations

from typing import Any

import httpx

from gtm.platform.config import get_settings

_PAGE = 100


class HeyReachError(Exception):
    pass


class HeyReach:
    def __init__(self, api_key: str, base: str | None = None) -> None:
        self.api_key = api_key
        self.base = (base or get_settings().heyreach_api_base).rstrip("/")

    async def _read(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        # HeyReach's read calls are POSTs with a filter in the body.
        try:
            async with httpx.AsyncClient(timeout=30) as http:
                response = await http.post(f"{self.base}{path}", json=body, headers={"X-API-KEY": self.api_key, "Accept": "application/json"})
        except httpx.HTTPError as error:
            raise HeyReachError(f"Couldn't reach HeyReach: {type(error).__name__}") from error
        if response.status_code != 200:
            raise HeyReachError(f"HeyReach answered {response.status_code}")
        found = response.json()
        return found if isinstance(found, dict) else {}

    async def connections(self, sender_id: str, page: int) -> tuple[list[dict[str, Any]], bool]:
        """One page of a sender's first-degree connections, and whether there's another."""
        found = await self._read("/MyNetwork/GetMyNetworkForSender", {"senderId": int(sender_id), "pageNumber": page, "pageSize": _PAGE})
        items = found.get("items") or []
        return items, (page + 1) * _PAGE < int(found.get("totalCount") or 0)

    async def conversations(self, sender_id: str, offset: int) -> tuple[list[dict[str, Any]], bool]:
        """One page of a sender's conversations, and whether there's another."""
        found = await self._read("/inbox/GetConversationsV2", {"filters": {"linkedInAccountIds": [int(sender_id)]}, "offset": offset, "limit": _PAGE})
        items = found.get("items") or []
        return items, offset + _PAGE < int(found.get("totalCount") or 0)
