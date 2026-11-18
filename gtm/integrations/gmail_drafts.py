"""Gmail drafts, for a mail a person sends themselves: make a draft in their mailbox, see whether it is still there, and read its thread to learn it was sent or answered.

It never sends: there is no call to messages.send or drafts.send here. It keeps no state and never logs or returns a token. Every problem becomes ToolSaysNo with plain words that are safe to show.
Making a draft needs the gmail.compose permission. The CRM's connect step asks for it (gtm.integrations.gmail.SCOPES, owner-approved 18 Nov); a mailbox connected before that has to be connected again.
"""
from __future__ import annotations

from typing import Any

from gtm.integrations.gmail import _LIMIT_REASONS, GmailClient, GmailError
from gtm.modules.content.tool_publish import ToolSaysNo

DRAFT_SCOPE = "https://www.googleapis.com/auth/gmail.compose"
DRAFT_SCOPES = frozenset({DRAFT_SCOPE, "https://www.googleapis.com/auth/gmail.modify", "https://mail.google.com/"})  # any one of these lets a draft be made
NEEDS_DRAFT_PERMISSION = "This mailbox has to be connected again with permission to make drafts."
RECONNECT = "This mailbox has to be connected to the CRM again."
_HEADERS = ("From", "To", "Subject")


def can_draft(scopes: Any) -> bool:
    """Whether what Google granted this mailbox includes making drafts."""
    return bool(DRAFT_SCOPES & set(scopes or ()))


def _reasons(response: Any) -> set[str]:
    try:
        error = response.json().get("error") or {}
    except ValueError:
        return set()
    if not isinstance(error, dict):
        return set()
    return {str(item.get("reason")) for item in error.get("errors") or [] if isinstance(item, dict)}


def _refusal(response: Any, doing: str) -> ToolSaysNo:
    """Gmail's no, in plain words. Never the response body: it can name the mailbox."""
    status = response.status_code
    reasons = _reasons(response)
    if status == 401:
        return ToolSaysNo(RECONNECT)
    if status == 429 or reasons & _LIMIT_REASONS:
        return ToolSaysNo("Gmail says this mailbox has hit a limit. Try again later.")
    if status == 403:
        return ToolSaysNo(NEEDS_DRAFT_PERMISSION)
    return ToolSaysNo(f"Gmail couldn't {doing} ({status}).")


async def _ask(client: GmailClient, method: str, path: str, token: str, doing: str, **kwargs: Any) -> Any:
    try:
        return await client._call(method, path, token, doing, **kwargs)
    except GmailError as error:
        raise ToolSaysNo(str(error)) from None


async def create_draft(client: GmailClient, token: str, raw: str, thread_id: str | None = None) -> dict[str, Any]:
    """Make one draft in the mailbox (users.drafts.create). Returns its draft id, its message id and its thread."""
    message = {"raw": raw, **({"threadId": thread_id} if thread_id else {})}
    response = await _ask(client, "POST", "/drafts", token, "make the draft", json={"message": message})
    if response.status_code >= 400:
        raise _refusal(response, "make the draft")
    body = response.json()
    made = body.get("message") or {}
    if not body.get("id"):
        raise ToolSaysNo("Gmail didn't say which draft it made.")
    return {"id": str(body["id"]), "message_id": made.get("id"), "thread_id": made.get("threadId")}


async def draft_exists(client: GmailClient, token: str, draft_id: str) -> bool:
    """Whether the draft is still a draft (users.drafts.get). Gone means it was sent or deleted; the thread says which."""
    response = await _ask(client, "GET", f"/drafts/{draft_id}", token, "look for the draft", params={"format": "minimal"})
    if response.status_code == 404:
        return False
    if response.status_code >= 400:
        raise _refusal(response, "look for the draft")
    return True


async def thread_messages(client: GmailClient, token: str, thread_id: str) -> list[dict[str, Any]]:
    """The messages of one thread, oldest first as Gmail gives them (users.threads.get, headers only, no body). Empty when the thread is gone."""
    response = await _ask(client, "GET", f"/threads/{thread_id}", token, "read the thread", params={"format": "metadata", "metadataHeaders": list(_HEADERS)})
    if response.status_code == 404:
        return []
    if response.status_code >= 400:
        raise _refusal(response, "read the thread")
    found: list[dict[str, Any]] = []
    for item in response.json().get("messages") or []:
        headers = {str(h.get("name") or "").lower(): str(h.get("value") or "") for h in (item.get("payload") or {}).get("headers") or [] if isinstance(h, dict)}
        found.append({"id": str(item.get("id") or ""), "labelIds": list(item.get("labelIds") or []), "internalDate": item.get("internalDate"), "from": headers.get("from", ""), "to": headers.get("to", ""), "subject": headers.get("subject", "")})
    return found
