"""Posting to a Google Chat space through its incoming webhook. A webhook address is a secret, so it's never logged or put in an error."""
from __future__ import annotations

import re

import httpx

from gtm.platform.config import get_settings

TIMEOUT_SECONDS = 15.0
_SPACE = re.compile(r"/v1/spaces/([^/?#]+)/messages")


class ChatError(Exception):
    """The post didn't go through. Never carries the address."""


def is_webhook(url: str | None) -> bool:
    """Only Google Chat's own addresses: the server posts to whatever is saved here."""
    return bool(url) and url.startswith(f"{get_settings().google_chat_base_url.rstrip('/')}/v1/spaces/") and _SPACE.search(url) is not None


def space_id(url: str | None) -> str:
    found = _SPACE.search(url or "")
    return found.group(1) if found else ""


def allowed_here(url: str | None) -> bool:
    """Staging runs on a copy of production's data, so outside production only an allowlisted space hears anything."""
    settings = get_settings()
    if settings.is_production:
        return True
    allowed = {space.strip() for space in (settings.ae_meeting_reminder_nonprod_chat_spaces or "").split(",") if space.strip()}
    return space_id(url) in allowed


async def post(url: str, text: str) -> None:
    if not is_webhook(url):
        raise ChatError("That isn't a Google Chat webhook address.")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as http:
            response = await http.post(url, json={"text": text})
    except httpx.HTTPError as exc:
        raise ChatError(f"Google Chat couldn't be reached ({type(exc).__name__}).") from None
    if response.status_code >= 400:
        raise ChatError(f"Google Chat answered {response.status_code}.")
