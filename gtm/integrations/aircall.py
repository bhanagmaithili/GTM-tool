"""Aircall's REST API, for calling (spec 54): its users, numbers and who's available, and starting a call from a rep's own Aircall
user. Nothing else; the classic app's webhook reads what Aircall reports back."""
from __future__ import annotations

from typing import Any

import httpx

_V1 = "https://api.aircall.io/v1"
_V2 = "https://api.aircall.io/v2"


class AircallError(Exception):
    def __init__(self, status_code: int, detail: str = "") -> None:
        self.status_code = status_code
        super().__init__(f"Aircall answered {status_code}{f': {detail}' if detail else ''}")


class Aircall:
    def __init__(self, api_id: str, api_token: str, *, timeout: float = 15) -> None:
        self._auth = (api_id, api_token)
        self._timeout = timeout

    async def _call(self, method: str, url: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=self._timeout, auth=self._auth) as http:
                response = await http.request(method, url, json=body)
        except httpx.HTTPError as error:
            raise AircallError(0, type(error).__name__) from error
        if response.status_code >= 400:
            raise AircallError(response.status_code)
        if response.status_code == 204 or not response.content:
            return {}
        found = response.json()
        return found if isinstance(found, dict) else {}

    async def list_users(self) -> list[dict[str, Any]]:
        return list((await self._call("GET", f"{_V2}/users")).get("users") or [])

    async def list_numbers(self) -> list[dict[str, Any]]:
        return list((await self._call("GET", f"{_V1}/numbers")).get("numbers") or [])

    async def list_user_availabilities(self) -> list[dict[str, Any]]:
        return list((await self._call("GET", f"{_V1}/users/availabilities")).get("users") or [])

    async def start_call(self, user_id: int, number_id: int, to: str) -> None:
        """Rings the user's Aircall app; when they answer, Aircall dials ``to`` from ``number_id``."""
        await self._call("POST", f"{_V1}/users/{user_id}/calls", {"number_id": number_id, "to": to})
