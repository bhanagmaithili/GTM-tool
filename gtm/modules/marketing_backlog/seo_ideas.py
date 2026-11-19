"""Technical SEO feeds content (A): a CRM rule, no agent and no spend, that turns what the CRM already knows into SEPARATE Suggested backlog items for a channel's owner to accept or reject.

Three kinds, each one idea per page (or per AI-answer gap), never repeated (the backlog's own duplicate guard: same fingerprint or title, rejected ones included, so a rejection is final):
- Refresh: a page of ours with >= 100 impressions in the last 4 weeks at an average position of 5 to 20 (close to page one, worth a refresh), from the Search Console rows.
- Fix: a content page (blog, pillar, comparison) with open Website sanity / Site audit findings; the idea lists up to 5 of them as evidence.
- AI-answer gap: an open finding of the AI answers audit; the idea is a piece that could win that answer.
Each lands in the plan channel for the page's kind (Pillar / Comparison / Blog or article channels), always Suggested, never Accepted, nothing sent or posted. At most CAP ideas a pass.
Customers are never named: only page titles, addresses, counts and the audit's own finding titles are used.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_backlog import inputs, service
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
from gtm.modules.marketing_plan.models import ChannelRecord

MIN_IMPRESSIONS, POS_FROM, POS_TO = 100, 5.0, 20.0
CAP = 10
FIX_EVIDENCE = 5
CHANNEL_WORDS = {"pillar": ("pillar",), "comparison": ("comparison",), "blog": ("blog", "article"), "article": ("blog", "article")}  # asset kind -> words in the channel's name
SANITY = ("website_sanity", "site")
AEO = "ai_answers"
SOURCE_NOTE = "Suggested by a CRM rule from {what}; a person accepts or rejects it."


def _channel(kind: str, channels: list[ChannelRecord]) -> ChannelRecord | None:
    words = CHANNEL_WORDS.get((kind or "").lower())
    return next((c for c in channels if words and any(w in c.name.lower() for w in words)), None)


def _ref(url: str) -> str:
    from gtm.modules.marketing_plan import findings

    return findings.norm_ref(url) or url


async def _make(session: AsyncSession, channel: ChannelRecord, *, title: str, why: str, evidence: list[dict[str, str]], fingerprint: str, fmt: str, now: datetime, key: str, what: str) -> bool:
    title = title[:300]
    dedupe = service.normalise(title)
    if not dedupe or await service.duplicate_reason(session, channel, key=dedupe, fingerprint=fingerprint) is not None:
        return False
    item = Item(id=uuid.uuid4(), channel_id=channel.id, kind="content_topic", title=title, why_now=why[:2000], evidence=evidence, suggested_format=fmt, source="agent", status="suggested", fingerprint=fingerprint[:120],
                dedupe_key=dedupe, idempotency_key=key, created_at=now, updated_at=now)  # fmt: skip
    session.add(item)
    await session.flush()
    service.log(session, item, None, "created", SOURCE_NOTE.format(what=what), now)
    return True


async def run(session: AsyncSession, now: datetime) -> dict[str, int]:
    """One pass: the counts of ideas made per kind. Safe to run any time (an idea already in the backlog, or rejected, is skipped)."""
    channels = [c for c in await session.scalars(select(ChannelRecord).where(ChannelRecord.points_to_motion.is_(None)).order_by(ChannelRecord.sort_order, ChannelRecord.name))]
    made = {"refresh": 0, "fix": 0, "aeo": 0}
    touched: set[uuid.UUID] = set()
    if not channels:
        return made
    key = f"seo:{now.date().isoformat()}"
    assets = {_ref(a.url): a for a in await session.scalars(select(AssetRecord).where(AssetRecord.url.is_not(None)).limit(5000))}

    def room() -> bool:
        return sum(made.values()) < CAP

    for row in sorted(await inputs.search_rows(session), key=lambda r: -(r.get("impressions") or 0)):  # refresh
        asset = assets.get(_ref(str(row.get("url") or "")))
        impressions, position = row.get("impressions") or 0, row.get("position") or 0
        if not room() or asset is None or impressions < MIN_IMPRESSIONS or not POS_FROM <= position <= POS_TO or (channel := _channel(asset.kind, channels)) is None:
            continue
        change = row.get("change_pct")
        why = f"{int(impressions)} impressions in the last 4 weeks at an average position of {position}" + (f"; clicks {change:+.0f}% against the 4 weeks before" if isinstance(change, (int, float)) else "")
        if await _make(session, channel, title=f"{asset.title} (refresh)", why=why, evidence=[{"source": "Search Console", "ref": asset.url, "excerpt": why}], fingerprint=f"seo:refresh:{_ref(asset.url)}", fmt="refresh", now=now, key=key, what="Search Console"):
            made["refresh"] += 1
            touched.add(channel.id)

    sanity = list(await session.execute(select(FindingRecord, AuditRecord.name).join(AuditRecord, AuditRecord.id == FindingRecord.audit_id).where(AuditRecord.key.in_(SANITY), FindingRecord.status == "open", FindingRecord.asset_ref.is_not(None)).order_by(FindingRecord.last_seen_at.desc()).limit(500)))
    per_page: dict[str, list[tuple[FindingRecord, str]]] = {}
    for finding, audit_name in sanity:
        per_page.setdefault(_ref(finding.asset_ref or ""), []).append((finding, audit_name))
    for ref, found in sorted(per_page.items(), key=lambda kv: -len(kv[1])):  # fix: the page with the most open findings first
        asset = assets.get(ref)
        if not room() or asset is None or (channel := _channel(asset.kind, channels)) is None:
            continue
        why = f"{len(found)} open finding{'s' if len(found) != 1 else ''} from the website checks on this page"
        evidence = [{"source": name, "ref": asset.url, "excerpt": f.title[:200]} for f, name in found[:FIX_EVIDENCE]]
        if await _make(session, channel, title=f"Fix: {asset.title}", why=why, evidence=evidence, fingerprint=f"seo:fix:{ref}", fmt="refresh", now=now, key=key, what="the website checks"):
            made["fix"] += 1
            touched.add(channel.id)

    gaps = list(await session.scalars(select(FindingRecord).join(AuditRecord, AuditRecord.id == FindingRecord.audit_id).where(AuditRecord.key == AEO, FindingRecord.status == "open").order_by(FindingRecord.last_seen_at.desc()).limit(100)))
    home = _channel("pillar", channels) or _channel("blog", channels)
    for gap in gaps:
        if not room() or home is None:
            break
        evidence = [{"source": "AI answers audit", "ref": gap.asset_ref or "ai_answers", "excerpt": gap.title[:200]}]
        if await _make(session, home, title=f"Win this AI answer: {gap.title}", why="The AI answers audit found an AI engine answering this without naming Beacon.", evidence=evidence, fingerprint=f"seo:aeo:{gap.fingerprint}", fmt="article", now=now, key=key, what="the AI answers audit"):
            made["aeo"] += 1
            touched.add(home.id)

    for channel_id in touched:
        await service.refresh_todo(session, channel_id, now)
    return made
