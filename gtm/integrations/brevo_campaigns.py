"""Brevo's side of a newsletter: make a draft campaign, send Brevo's own test of it, and read where it stands.

This client has no way to send or schedule a campaign to its list: no sendNow, no scheduledAt, no status change. A person does that in Brevo.
It holds no state, and the key is never logged, returned or put in an error.
"""
from __future__ import annotations

import re
from typing import Any

import httpx

from gtm.modules.content.tool_publish import ToolSaysNo

BASE = "https://api.brevo.com/v3"
KEY_REFUSED = "Brevo refused the key saved in Settings, Integrations."
_TIMEOUT = 30


class BrevoCampaigns:
    """Drafts, tests and reads only. There is deliberately nothing here that sends a campaign to its list."""

    def __init__(self, api_key: str, http: httpx.AsyncClient | None = None) -> None:
        self._key, self._http = api_key, http

    async def _call(self, method: str, path: str, doing: str, **kwargs: Any) -> httpx.Response:
        headers = {"api-key": self._key, "accept": "application/json"}
        try:
            if self._http is not None:
                return await self._http.request(method, f"{BASE}{path}", headers=headers, **kwargs)
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                return await client.request(method, f"{BASE}{path}", headers=headers, **kwargs)
        except httpx.HTTPError:
            raise ToolSaysNo(f"Brevo couldn't {doing}: it couldn't be reached.") from None

    def _refusal(self, response: httpx.Response, doing: str) -> ToolSaysNo:
        status = response.status_code
        if status in (401, 403):
            return ToolSaysNo(KEY_REFUSED)
        words = ""
        try:
            body = response.json()
            words = str(body.get("message") or "") if isinstance(body, dict) else ""
        except ValueError:
            pass
        if self._key:
            words = words.replace(self._key, "[key]")
        return ToolSaysNo(f"Brevo couldn't {doing} ({status})" + (f": {words[:200]}" if words.strip() else "."))

    async def create_draft(self, *, name: str, subject: str, html: str, sender_name: str, sender_email: str, list_id: int, reply_to: str | None = None, tag: str | None = None,
                           template_id: int | None = None, params: dict[str, str] | None = None, preview_text: str | None = None) -> int:  # fmt: skip
        """A new campaign for one list, left as a draft (no schedule is given, so Brevo sends nothing). Returns Brevo's id for it.

        With a template_id the campaign is made from that Brevo template and `params` fill its {{ params.X }} places; htmlContent is then left out (Brevo uses the template when there is none)."""
        payload: dict[str, Any] = {"name": name, "subject": subject, "sender": {"name": sender_name, "email": sender_email}, "recipients": {"listIds": [int(list_id)]}}
        if template_id:
            payload["templateId"], payload["params"] = int(template_id), dict(params or {})
        else:
            payload["htmlContent"] = html
        if reply_to:
            payload["replyTo"] = reply_to
        if preview_text:
            payload["previewText"] = preview_text
        if tag:
            payload["tag"] = tag
        response = await self._call("POST", "/emailCampaigns", "make the draft", json=payload)
        if response.status_code == 405 and "tag" in payload and re.search(r"\btag\b", response.text, re.I):
            payload.pop("tag")  # Brevo's plan does not allow campaign tags ("not allowed to avail tag option"): make the draft once more without it
            response = await self._call("POST", "/emailCampaigns", "make the draft", json=payload)
        if response.status_code >= 400:
            raise self._refusal(response, "make the draft")
        try:
            return int(response.json()["id"])
        except (ValueError, KeyError, TypeError):
            raise ToolSaysNo("Brevo made no draft: its answer had no campaign id.") from None

    async def update_draft(self, campaign_id: int, *, subject: str | None = None, html: str | None = None, params: dict[str, str] | None = None, preview_text: str | None = None) -> None:
        """Change a campaign that is still a draft: its subject and either its HTML or its template params. It only ever sends the fields given; there is no schedule, no send and no status change here."""
        payload: dict[str, Any] = {}
        if subject is not None:
            payload["subject"] = subject
        if html is not None:
            payload["htmlContent"] = html
        if params is not None:
            payload["params"] = dict(params)
        if preview_text is not None:
            payload["previewText"] = preview_text
        response = await self._call("PUT", f"/emailCampaigns/{int(campaign_id)}", "update the draft", json=payload)
        if response.status_code >= 400:
            raise self._refusal(response, "update the draft")

    async def template(self, template_id: int) -> dict[str, Any] | None:
        """A Brevo email template (id, name, whether it is active), read only. None when Brevo has no such template."""
        response = await self._call("GET", f"/smtp/templates/{int(template_id)}", "read the template")
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise self._refusal(response, "read the template")
        try:
            body = response.json()
        except ValueError:
            raise ToolSaysNo("Brevo's answer about the template couldn't be read.") from None
        return body if isinstance(body, dict) else None

    async def send_test(self, campaign_id: int, addresses: list[str]) -> None:
        """Brevo's own test email of a draft, to these addresses only. The caller decides which addresses are allowed."""
        response = await self._call("POST", f"/emailCampaigns/{int(campaign_id)}/sendTest", "send the test", json={"emailTo": list(addresses)})
        if response.status_code >= 400:
            raise self._refusal(response, "send the test")

    async def campaign(self, campaign_id: int) -> dict[str, Any] | None:
        """The campaign as Brevo has it (status, sentDate, shareLink, statistics). None when Brevo no longer has it."""
        response = await self._call("GET", f"/emailCampaigns/{int(campaign_id)}", "read the campaign")
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise self._refusal(response, "read the campaign")
        try:
            body = response.json()
        except ValueError:
            raise ToolSaysNo("Brevo's answer about the campaign couldn't be read.") from None
        return body if isinstance(body, dict) else None
