"""Leads counted per landing page and per marketing asset (X-4, 17 Nov 2026). Read-only; test leads and sets-aside are left out; Marketing side only (partnership leads are not counted)."""
from __future__ import annotations

from collections import Counter
from urllib.parse import urlsplit

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake.models import InboundLeadRecord as Lead

NO_PAGE = "No page recorded"
NO_ASSET = "No asset"


class CountRow(BaseModel):
    name: str
    leads: int


class LeadsByPage(BaseModel):
    pages: list[CountRow]
    assets: list[CountRow]
    total: int


def page_of(url: str | None) -> str:
    """The page without its query or fragment: /case-study/acme on beacon.li, or the text as sent if it is not an address."""
    text = (url or "").strip()
    if not text:
        return NO_PAGE
    try:
        parts = urlsplit(text)
    except ValueError:
        return text[:200]
    return f"{parts.netloc}{parts.path.rstrip('/') or '/'}"[:200] if parts.netloc else text.split("?")[0][:200]


async def count(session: AsyncSession) -> LeadsByPage:
    rows = (await session.execute(select(Lead.attribution, Lead.side).where(Lead.is_test.is_(False), Lead.status != "test"))).all()
    pages: Counter[str] = Counter()
    assets: Counter[str] = Counter()
    total = 0
    for attribution, side in rows:
        if side == "partnership":
            continue
        total += 1
        pages[page_of((attribution or {}).get("landing_page_url"))] += 1
        assets[(attribution or {}).get("asset") or NO_ASSET] += 1
    ordered = lambda c: [CountRow(name=name, leads=n) for name, n in c.most_common()]  # noqa: E731
    return LeadsByPage(pages=ordered(pages), assets=ordered(assets), total=total)
