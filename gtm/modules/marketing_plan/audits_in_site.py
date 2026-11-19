"""site (Site audit, agent 6afa7072…): the pages to read and what the agent checks them against.

Sent as ``pages`` [{page_id, url, page_type, customer, known_meta_description}] (at most 5 a run: the agent reads each with Exa, which costs per page; the five rotate by week so a month covers the live pages),
(``site_default_meta`` is not sent: the CRM holds no such text; the agent is told so by its absence), ``naming_rules`` {nameable [customer], anonymised [{label, aliases}], not_used [], pending []},
``approved_facts`` [{fact_id, customer, text}], ``known_urls`` [every live address the CRM knows, 500 at most] and ``max_link_checks``.
An anonymised customer is sent only as its stand-in label, with no aliases: its real name never leaves the CRM (the claims audit follows the same rule), so the agent cannot flag a real name from here.
No live page = no paid run, with a plain reason. Read-only.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_plan import audits_claims
from gtm.modules.marketing_plan import audits_sanity as sanity
from gtm.platform.types import utc_now_naive

PAGES = 5
MAX_LINK_CHECKS = 20
KNOWN_URLS = 500
TYPES = {"pillar": "pillar", "comparison": "comparison", "blog": "blog", "article": "blog", "roi_calculator": "roi_calculator", "case_study": "case_study", "account_page": "account_page"}


CALLBACK = ("Answer with {findings:[{title, detail, excerpt, channel, severity, fingerprint, asset_ref, url}], summary, complete: true only if you checked every page you were sent, checked: [the pages you did check]}. "
            "When a finding is about text or figures on a page, put the EXACT sentence from the page in excerpt, copied word for word (never paraphrase, round or recompute a number): the CRM checks it against the live page. "
            "Keep it short: findings concise; checked is a count or at most 20 URLs, never the whole site (a long answer is cut off).")


def page_type(kind: str | None) -> str:
    return TYPES.get((kind or "").strip().lower().replace(" ", "_"), "other")  # other = the agent's "Technical SEO and site fixes" list


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None, need_pages: bool = True) -> tuple[dict[str, Any], str | None]:
    """``need_pages`` False (website_sanity: Studio adds the sitemap itself) sends the rest even when the CRM knows no live page."""
    assets = list(await session.scalars(select(AssetRecord).where(AssetRecord.url.is_not(None), AssetRecord.status == "posted").order_by(AssetRecord.posted_at.desc().nullslast(), AssetRecord.id).limit(sanity.CAP)))
    if not assets and need_pages:
        return {}, "No data yet: no live page to audit."
    week = utc_now_naive().isocalendar()[1]
    start = (week * PAGES) % len(assets) if assets else 0
    chosen = (assets + assets)[start:start + PAGES] if len(assets) > PAGES else assets
    urls = [a.url for a in chosen]
    metas = {p.live_url: p.publish_meta_description for p in await session.scalars(select(Piece).where(Piece.live_url.in_(urls)))}
    base = await audits_claims.inputs(session, "site")
    facts = [{"fact_id": f["fact_id"], "customer": f.get("display_name") or "a customer", "text": f["text"]} for f in base.get("approved_facts", [])]
    permissions = base.get("client_permissions", [])
    nameable = sorted({c["client"] for c in permissions if c.get("named") and c.get("name_ok")})
    anonymised = [{"label": label, "aliases": []} for label in sorted({c["client"] for c in permissions if not c.get("named")})]
    pages = [{"page_id": str(a.id), "url": a.url, "page_type": page_type(a.kind), "customer": None, "known_meta_description": metas.get(a.url)} for a in chosen]
    data = {"pages": pages, "naming_rules": {"nameable": nameable, "anonymised": anonymised, "not_used": [], "pending": []}, "approved_facts": facts, "known_urls": [a.url for a in assets[:KNOWN_URLS]], "max_link_checks": MAX_LINK_CHECKS}
    data["callback"] = CALLBACK
    return data, None
