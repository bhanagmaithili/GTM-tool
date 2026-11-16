"""Search a connected mailbox, read-only: the ids of the messages a Gmail query finds. Used to count the replies to a newsletter.

It reads nothing but ids, changes nothing in the mailbox, sends nothing, and never logs a token.
"""
from __future__ import annotations

from datetime import datetime, timezone

from gtm.integrations.gmail import GmailClient, _problem

MAX_IDS = 2000


def reply_query(subject: str, after: datetime) -> str:
    """Mail in the inbox answering this subject ("Re: <subject>") since this moment (naive UTC)."""
    words = subject.replace('"', " ").strip()
    since = int(after.replace(tzinfo=after.tzinfo or timezone.utc).timestamp())
    return f'in:inbox subject:"Re: {words}" after:{since}'


async def message_ids(gmail: GmailClient, access_token: str, query: str, limit: int = MAX_IDS) -> list[str]:
    """Every message id the query finds, newest first, up to ``limit``. GmailError when Gmail says no."""
    found: list[str] = []
    token: str | None = None
    while len(found) < limit:
        params = {"q": query, "maxResults": min(500, limit - len(found)), **({"pageToken": token} if token else {})}
        response = await gmail._call("GET", "/messages", access_token, "search the mailbox", params=params)
        if response.status_code >= 400:
            raise _problem(response, "search the mailbox")
        body = response.json()
        found.extend(str(item["id"]) for item in body.get("messages") or [] if item.get("id"))
        token = body.get("nextPageToken")
        if not token:
            break
    return list(dict.fromkeys(found))[:limit]
