"""community_scout: the watched pages, read by the CRM (the scout agent cannot browse, a link alone gives it nothing).

Each watch-list line (or the audit's plain watch text while the list is empty) is turned into an address, fetched by ``page_text`` (GET only, public https hosts only, no redirect to a private address,
10 s, 200 KB, no cookies) and sent as ``pages`` [{item_id, url, name, kind, keywords, text, error?}] (at most 8, the text cut to 20,000 characters). ``r/name`` is read as https://www.reddit.com/r/name/new/,
a bare host as https://host. A page the CRM could not read goes in with its ``error`` and an empty text; when no page could be read the run is skipped with that reason (no paid call, nothing closed).
Many sites (Reddit, LinkedIn, Slack) refuse a plain request: those show as errors, never as a success. A subreddit is read through Reddit's official API when the Reddit reader connection (Settings) is saved and on;
otherwise the plain page read is tried and the reason says "Reddit is not connected". Read-only.
"""
from __future__ import annotations

import asyncio
import re
from urllib.parse import urlsplit
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.community_watch import service as watch_service
from gtm.modules.marketing_plan import page_text
from gtm.modules.marketing_plan.audit_models import AuditRecord

SOURCES = 8
TEXT = 20000


NOT_CONNECTED = "Reddit is not connected (save the Reddit reader's client id and secret in Settings and switch it on)"


def subreddit(line: str) -> str | None:
    """The community name when the line is a subreddit (r/name or a reddit.com/r/name address), else None."""
    match = re.match(r"^(?:https?://(?:www\.|old\.)?reddit\.com)?/?r/([\w-]+)(?:/.*)?$", (line or "").strip(), re.I)
    return match.group(1) if match else None


def posts_text(posts: list[dict[str, Any]]) -> str:
    """The posts as plain lines the agent can quote: title, the thread link, who and how many replies, the start of the text."""
    return "\n".join(f"- {p['title']} | thread: {p['link']} | u/{p['author']}, {p['comments']} replies | {' '.join(p['body'].split())[:400]}" for p in posts)


def address(line: str) -> str:
    line = (line or "").strip()
    if re.match(r"^/?r/[\w-]+/?$", line):
        return f"https://www.reddit.com/r/{line.strip('/').split('/')[-1]}/new/"
    if re.match(r"^https?://", line):
        return re.sub(r"^http://", "https://", line)
    return f"https://{line}" if re.match(r"^[\w.-]+\.[a-z]{2,}(/\S*)?$", line, re.I) else ""


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None) -> tuple[dict[str, Any], str | None]:
    rows = await watch_service.for_scout(session)
    if not rows:
        audit = await session.scalar(select(AuditRecord).where(AuditRecord.key == "community_scout"))
        rows = [{"name": line.strip(), "kind": None, "url": line.strip(), "keywords": ""} for line in ((audit.watch if audit else "") or "").splitlines() if line.strip()]
    if not rows:
        return {}, None  # audits_run says the watch list is empty
    rows = rows[:SOURCES]
    allowed_hosts = {h for h in (urlsplit(address(r.get("url") or r.get("name") or "")).hostname for r in rows) if h}  # a redirect may only go to another host on the watch list

    from gtm.integrations.brevo import ToolError
    from gtm.modules.tool_sync import reddit_api_spec

    reddit = await reddit_api_spec.client_for(session)

    async def one(row: dict) -> dict[str, Any]:
        url = address(row.get("url") or row.get("name") or "")
        sub = subreddit(row.get("url") or row.get("name") or "")
        if sub and reddit is not None:  # Reddit's official API: the HTML page is refused to the CRM
            item: dict[str, Any] = {"item_id": url, "url": url, "text": "", "name": row.get("name"), "kind": row.get("kind"), "keywords": row.get("keywords")}
            try:
                item["text"] = posts_text(await reddit.new_posts(sub))[:TEXT]
                if not item["text"]:
                    item["error"] = "no recent posts"
            except ToolError as why:
                item["error"] = str(why)
            return item
        item = await page_text.fetch(url, hosts=allowed_hosts, public=True) if url else {"item_id": row.get("name"), "url": row.get("url"), "text": "", "error": "not an address the CRM can open"}
        item.update({"name": row.get("name"), "kind": row.get("kind"), "keywords": row.get("keywords")})
        if sub and item.get("error"):
            item["error"] = f"{NOT_CONNECTED}; the plain page read failed too: {item['error']}"
        item["text"] = item["text"][:TEXT]
        return item

    pages = list(await asyncio.gather(*(one(r) for r in rows)))
    if not any(p["text"] for p in pages):
        if all(str(p.get("error") or "").startswith(NOT_CONNECTED) for p in pages):
            return {}, f"No data yet: {NOT_CONNECTED}, and every community on the watch list is a Reddit one."
        why = "; ".join(f"{p.get('name') or p['url']}: {p.get('error')}" for p in pages)[:400]
        return {}, f"No data yet: none of the watched pages could be read by the CRM ({why})."
    return {"pages": pages}, None
