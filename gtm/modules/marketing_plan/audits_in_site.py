"""site (Site audit, agent 6afa7072…): the pages to read and what the agent checks them against.

Sent as ``pages`` [{page_id, url, page_type, customer, known_meta_description}] (at most 5 a run: the agent reads each with Exa, which costs per page; the five rotate by week so a month covers the live pages),
``site_default_meta`` (the meta description the site falls back to; from the Marketing settings, else the home page's recorded one; None when nobody has given it, which the preflight reports), ``naming_rules`` {nameable [customer], anonymised [{label, aliases}], not_used [], pending []},
``approved_facts`` [{fact_id, customer, text}], ``known_urls`` [every live address the CRM knows, 500 at most] and ``max_link_checks``.
An anonymised customer is sent only as its stand-in label, with no aliases: its real name never leaves the CRM (the claims audit follows the same rule), so the agent cannot flag a real name from here.
All six keys are ALWAYS sent (an empty list is sent as [], never dropped: the agent said 'not provided' for a missing key). Pages are chosen by Search Console weight when the register has it. No live page = no paid run, with a plain reason. Read-only.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.google_sync import search_rows
from gtm.modules.marketing_plan import audits_claims
from gtm.modules.marketing_plan import audits_sanity as sanity
from gtm.platform.types import utc_now_naive

PAGES = 3  # pages per call: the contract allows 5, but 5 overran the agent's 16,000-token reply (two real runs came back cut off), so 3
RUN_PAGES = 6  # pages one run covers: split into calls of 3, one after another (6 = two calls); never more than this per run
HOST = "beacon.li"
MAX_LINK_CHECKS = 50  # the contract's limit for the agent's own link checks (22 Nov, Phase 2 pilot)
SETTING = "site_default_meta"  # the Marketing settings (intent block) key an admin or the Marketing agent saves the site's fallback meta description under
KNOWN_URLS = 500
TYPES = {"pillar": "pillar", "comparison": "comparison", "blog": "blog", "article": "blog", "roi_calculator": "roi_calculator", "case_study": "case_study", "account_page": "account_page", "use_case": "use_case", "landing": "landing", "page": "other"}


CALLBACK = ("Answer with {findings:[{title, detail, excerpt, channel, severity, fingerprint, asset_ref, url}], summary, complete: true only if you checked every page you were sent, checked: [the pages you did check]}. "
            "When a finding is about text or figures on a page, put the EXACT sentence from the page in excerpt, copied word for word (never paraphrase, round or recompute a number): the CRM checks it against the live page. "
            "Keep it short: findings concise; checked is a count or at most 20 URLs, never the whole site (a long answer is cut off).")


def page_type(kind: str | None) -> str:
    return TYPES.get((kind or "").strip().lower().replace(" ", "_"), "other")  # other = the agent's "Technical SEO and site fixes" list


async def weights(session: AsyncSession) -> dict[str, int]:
    """Search Console impressions per page address (the page's weight); empty when the sync has stored nothing for the register."""
    return {r["url"]: int(r.get("impressions") or 0) for r in await search_rows.search_rows(session, limit=search_rows.MAX_PAGES) if r.get("url")}


async def site_default_meta(session: AsyncSession, assets: list[AssetRecord]) -> str | None:
    """The site's fallback meta description: the saved Marketing setting, else the home page's recorded description, else None (nobody has said, nothing is invented)."""
    from gtm.modules.sourcing.settings import load

    saved = str(((await load(session)).intent or {}).get(SETTING) or "").strip()
    if saved:
        return saved
    for a in assets:
        path = (a.url or "").split("://", 1)[-1].split("/", 1)[-1].split("?")[0].strip("/")
        if not path:  # the home page
            meta = await session.scalar(select(Piece.publish_meta_description).where(Piece.live_url == a.url))
            return (meta or "").strip() or None
    return None


def https_url(url: str | None) -> str | None:
    """A full https beacon.li address (http is upgraded, a host that is not beacon.li or www.beacon.li is not a page of ours), else None."""
    raw = (url or "").strip()
    host = raw.split("://", 1)[-1].split("/", 1)[0].lower() if "://" in raw else ""
    if not raw or host not in (HOST, "www." + HOST):
        return None
    return "https://" + raw.split("://", 1)[1]


def path_of(url: str) -> str:
    """An internal path ('/blog/x'), the form the agent's known_urls and link checks use."""
    rest = url.split("://", 1)[-1].split("/", 1)
    return "/" + (rest[1].split("?")[0].split("#")[0] if len(rest) > 1 else "")


def chunks(pages: list[dict[str, Any]], size: int = PAGES) -> list[list[dict[str, Any]]]:
    return [pages[i:i + size] for i in range(0, len(pages), size)]


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None, need_pages: bool = True) -> tuple[dict[str, Any], str | None]:
    """``need_pages`` False (website_sanity: Studio adds the sitemap itself) sends the rest even when the CRM knows no live page. ``pages`` holds up to RUN_PAGES rows; the run sends them to the agent 3 at a time."""
    found = list(await session.scalars(select(AssetRecord).where(AssetRecord.url.is_not(None), AssetRecord.status == "posted").order_by(AssetRecord.posted_at.desc().nullslast(), AssetRecord.id).limit(sanity.CAP)))
    assets = [a for a in found if https_url(a.url)]  # the agent audits our own site: a full https beacon.li address
    if not assets and need_pages:
        return {}, "No data yet: no live page to audit."
    weight = await weights(session)
    assets.sort(key=lambda a: (-weight.get(a.url or "", 0), a.url or ""))  # heaviest first when Search Console has numbers (a stable order otherwise); the pages of a run rotate by week through this order
    from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
    from gtm.modules.marketing_plan.findings import norm_ref

    open_refs = {r for r in (norm_ref(x) for x in await session.scalars(select(FindingRecord.asset_ref).join(AuditRecord, AuditRecord.id == FindingRecord.audit_id).where(AuditRecord.key.in_(("site", "website_sanity")), FindingRecord.status == "open", FindingRecord.asset_ref.is_not(None)))) if r}
    first = [a for a in assets if norm_ref(a.url) in open_refs]  # pages with an open finding are re-checked first: a fix is only confirmed (or found still wrong) by looking at the page again
    rest = [a for a in assets if norm_ref(a.url) not in open_refs]
    week = utc_now_naive().isocalendar()[1]
    room = max(RUN_PAGES - len(first), 0)
    start = (week * RUN_PAGES) % len(rest) if rest else 0
    chosen = [*first[:RUN_PAGES], *(((rest + rest)[start:start + room]) if len(rest) > room else rest[:room])]
    urls = [a.url for a in chosen]
    metas = {p.live_url: p.publish_meta_description for p in await session.scalars(select(Piece).where(Piece.live_url.in_(urls)))}
    base = await audits_claims.inputs(session, "site")
    facts = [{"fact_id": f["fact_id"], "customer": f.get("display_name") or None, "text": f["text"]} for f in base.get("approved_facts", [])]
    permissions = base.get("client_permissions", [])
    nameable = sorted({c["client"] for c in permissions if c.get("named") and c.get("name_ok")})
    anonymised = [{"label": label, "aliases": []} for label in sorted({c["client"] for c in permissions if not c.get("named")})]
    pages = [{"page_id": str(a.id), "url": https_url(a.url), "page_type": page_type(a.kind), "customer": None, "known_meta_description": metas.get(a.url)} for a in chosen]  # exactly the contract's five keys
    known = list(dict.fromkeys(path_of(https_url(a.url) or "") for a in assets))[:KNOWN_URLS]
    data = {"pages": pages, "naming_rules": {"nameable": nameable, "anonymised": anonymised, "not_used": [], "pending": []}, "approved_facts": facts, "known_urls": known, "max_link_checks": MAX_LINK_CHECKS, "site_default_meta": await site_default_meta(session, assets)}
    data["callback"] = CALLBACK
    return data, None
