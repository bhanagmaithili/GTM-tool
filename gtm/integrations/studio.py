"""Calling Agent Studio (spec section 29): a workflow's webhook, or ``runAgent`` for a single-agent job. Results come back to the CRM's own endpoint.

A webhook address holds its own key, so nothing here ever puts one in a message or a log. httpx logs every request's address at INFO,
which is why that logger stays at WARNING.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from gtm.platform.config import get_settings

logging.getLogger("httpx").setLevel(logging.WARNING)

TIMEOUT_SECONDS = 30.0
# Studio's IDs are Mongo ObjectIds: 24 hexadecimal characters.
_ID = re.compile(r"[0-9a-fA-F]{24}")


class StudioError(Exception):
    """Studio refused a call or couldn't be reached. Never carries a key or a webhook address."""


class StudioTimeout(StudioError):
    """The call was sent but Studio did not answer in time: the run MAY have started, so a paid run must never be sent again for it."""


class StudioNotConnected(StudioError):
    """Something it needs hasn't been set in Settings, so nothing was sent, and trying again won't help."""


def looks_like_id(value: str) -> bool:
    return bool(_ID.fullmatch(value.strip()))


@dataclass(frozen=True)
class AgentAccess:
    api_key: str
    api_secret: str
    user_id: str | None
    callback_url: str
    callback_token: str


class Studio(Protocol):
    async def trigger_workflow(self, url: str, body: dict[str, Any]) -> None: ...

    async def run_agent(self, access: AgentAccess, *, agent_id: str, query: str, metadata: dict[str, str]) -> None: ...


class StudioClient:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    async def _post(self, url: str, body: dict[str, Any], doing: str, headers: dict[str, str] | None = None) -> None:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
                response = await client.post(url, json=body, headers=headers)
        except httpx.TimeoutException as exc:
            raise StudioTimeout(f"Studio did not answer in time when {doing} ({type(exc).__name__}); the run may have started, so it was not sent again") from None
        except httpx.HTTPError as exc:
            raise StudioError(f"Studio couldn't be reached when {doing} ({type(exc).__name__})") from None
        except (httpx.InvalidURL, ValueError) as exc:
            # What's saved can't go in a request at all, as with text pasted by mistake. Trying again won't help, and the message never holds the value.
            raise StudioNotConnected(f"A saved key or address can't be used when {doing} ({type(exc).__name__}). Paste it again in Settings.") from None
        # A webhook answers 200, and runAgent 202: it's accepted the job, and the answer comes back on its own.
        if not response.is_success:
            raise StudioError(f"Studio answered {response.status_code} when {doing}")

    async def trigger_workflow(self, url: str, body: dict[str, Any]) -> None:
        """Start a workflow. Studio only says it heard: the result comes back on its own, carrying ``crm_run_id``."""
        await self._post(url, body, "starting a workflow")

    async def run_agent(self, access: AgentAccess, *, agent_id: str, query: str, metadata: dict[str, str]) -> None:
        callback = {"url": access.callback_url, "method": "POST", "headers": {"Authorization": f"Bearer {access.callback_token}"}, "requestMetadata": {"metadata": metadata}}
        body = {"id": agent_id, "type": "agent", "metadata": {}, "query": query, "source": "beacon-crm", "createNewSession": True, "callback": {"transport": "https", "config": callback}}
        if access.user_id:
            body["userId"] = access.user_id
        await self._post(f"{self._base_url}/api/v1/runAgent", body, "starting an agent", {"X-Api-Key": access.api_key, "X-Api-Secret": access.api_secret})


def studio_client() -> StudioClient:
    return StudioClient(get_settings().studio_external_base)
