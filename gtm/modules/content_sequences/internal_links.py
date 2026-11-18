"""Live pages the draft can link to: ``internal_links`` in the pipeline's input (top level and inside ``request``), so the content pipeline agent can fill the draft's own internal_links (the Checker asks for at least two).

5 to 10 ``{title, url, asset_id}`` items (the same list also goes as ``site_map``, which the live Studio pipeline reads) from marketing assets of kind page or article that already have a live address (one once tidied by ``normalise_url``, so two assets with one address give one link).
Assets of the same channel or program come first, then the newest. A page whose title or address names an anonymised customer is left out, and the piece's own asset is never its own link. Read only: nothing is written or sent, and there is no switch.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import plain_names
from gtm.modules.marketing_assets.metrics_parse import normalise_url
from gtm.modules.marketing_assets.models import AssetRecord

KINDS = ("page", "article")
CAP = 10


def _same(a: str | None, b: str | None) -> bool:
    left, right = (plain_names.plain(a) or "").strip().lower(), (plain_names.plain(b) or "").strip().lower()
    return bool(left) and left == right


async def for_brief(session: AsyncSession, *, channel: str | None, program: str | None, hidden: dict[str, str] | None = None, own_asset_id: Any = None, cap: int = CAP) -> list[dict[str, str]]:
    """The links, same channel or program first then newest, at most ``cap``. ``hidden`` are the customer names that must not leave (lower case keys)."""
    rows = (await session.scalars(select(AssetRecord).where(AssetRecord.kind.in_(KINDS), AssetRecord.url.is_not(None)))).all()
    names = [n for n in (hidden or {}) if n]
    found = []
    for a in rows:
        key = normalise_url(a.url)
        text = f"{a.title} {a.url}".lower()
        if key is None or not (a.title or "").strip() or a.id == own_asset_id or any(n in text for n in names):
            continue
        near = _same(a.channel, channel) or _same(a.program, program)
        found.append((not near, -(a.posted_at or a.created_at).timestamp() if (a.posted_at or a.created_at) else 0.0, key, a))
    found.sort(key=lambda r: r[:3])
    out, seen = [], set()
    for _, _, key, a in found:
        if key in seen:
            continue
        seen.add(key)
        out.append({"title": a.title.strip(), "url": a.url.strip(), "asset_id": str(a.id)})
        if len(out) >= cap:
            break
    return out
