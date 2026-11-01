"""What has to be true before a draft is saved or sent: links exactly as the library has them, and pricing seen by John or Rakesh (spec 33.16, 33.3)."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sales_library import service as library

_PRICING = re.compile(
    r"[$£€]\s?\d|\b(usd|gbp|eur)\s?\d|\bpric(e|es|ed|ing)\b|\bdiscount|\bcommercial terms\b|\bper (seat|user|licen[cs]e|annum|token)\b|\b(\d[\d,.]*\s?[km]?|fees?|costs?|charges?|pay|paying)\s+per year\b|\b(annual|platform|licen[cs]e|subscription) (fee|cost|contract)\b|\bquote\b|\bacv\b|\border form\b",
    re.I,
)
_URL = re.compile(r"https?://[^\s<>\"')\]]+")
_LIBRARY_HOSTS = ("docs.google.com", "drive.google.com", "forms.gle", "youtube.com", "youtu.be")
_NOT_CLAIMED = re.compile(r"\biso[\s/-]*(iec)?[\s/-]*42001\b", re.I)


def mentions_pricing(*texts: Any) -> bool:
    """Reading too much into a line costs a look from John or Rakesh. Missing one sends a price nobody approved."""
    return any(_PRICING.search(str(text)) for text in texts if text)


def unclaimed_flags(*texts: Any) -> list[str]:
    """Beacon doesn't hold ISO 42001, so an agent saying so has to be caught before it goes."""
    if any(_NOT_CLAIMED.search(str(text)) for text in texts if text):
        return ["This mentions ISO 42001, which Beacon doesn't hold. Take it out before this goes."]
    return []


def _is_internal(audience: str | None) -> bool:
    return (audience or "").strip().lower().startswith("internal")


def _clean_name(value: Any) -> str:
    return str(value or "").strip()


async def clean_attachments(session: AsyncSession, raw: Any, *, made_here: frozenset[str] = frozenset()) -> tuple[list[dict[str, Any]], list[str]]:
    """Every URL has to match the library exactly. A near miss is swapped for the row of the same name, and anything else is removed and flagged. A link that failed its check never goes."""
    items, proof = await library.known_links(session)
    by_name: dict[str, Any] = {}
    for row in items.values():
        current = by_name.get(row.name.strip().lower())
        if current is None or (_is_internal(current.audience) and not _is_internal(row.audience)):
            by_name[row.name.strip().lower()] = row
    videos = {row.video_name.strip().lower(): row for row in proof.values() if row.video_name}
    kept: list[dict[str, Any]] = []
    flags: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        url, name, reason = _clean_name(item.get("url")), _clean_name(item.get("name")), _clean_name(item.get("reason"))
        if url in made_here or (url in proof and proof[url].link_ok is not False):
            kept.append({"name": name or url, "url": url, "reason": reason})
            continue
        if url in proof:
            flags.append(f'"{name or url}" was taken off: its link failed the check, and it\'s on Annie\'s list to fix.')
            continue
        row = items.get(url)
        near_miss = row is None
        if row is None:
            found = by_name.get(name.lower())
            video = videos.get(name.lower())
            if found is None and video is None:
                flags.append(f'"{name or url}" was taken off: its link isn\'t in the Sales Library.')
                continue
            if found is None:
                if video.link_ok is False:
                    flags.append(f'"{name}" was taken off: its link failed the check, and it\'s on Annie\'s list to fix.')
                    continue
                kept.append({"name": name, "url": video.video_link, "reason": reason})
                flags.append(f'The link for "{name}" didn\'t match the proof sheet, so it was replaced with the one there.')
                continue
            row = found
        if _is_internal(row.audience):
            flags.append(f'"{row.name}" was taken off: it\'s internal, not for a prospect.')
            continue
        if row.link_ok is False:
            flags.append(f'"{row.name}" was taken off: its link failed the check, and it\'s on Annie\'s list to fix.')
            continue
        if not library.usable(row):
            flags.append(f'"{row.name}" was taken off: the library has it as {row.status or "not ready"}.')
            continue
        if near_miss:
            flags.append(f'The link for "{name}" didn\'t match the library, so it was replaced with the one there.')
        kept.append({"name": row.name, "url": row.link, "reason": reason})
    return kept, flags


def stray_links(body: str | None, kept: list[dict[str, Any]], known: set[str]) -> list[str]:
    """Google and video links typed into the words that the library doesn't know, for the AE to look at before sending."""
    flags = []
    allowed = known | {item["url"] for item in kept}
    for url in _URL.findall(body or ""):
        if any(host in url for host in _LIBRARY_HOSTS) and url.rstrip(".,") not in allowed:
            flags.append(f"This link in the words isn't in the Sales Library: {url.rstrip('.,')}")
    return flags
