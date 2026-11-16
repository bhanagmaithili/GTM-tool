"""Spend against each campaign's cap (from the ad exports) and budget-move proposals. Marketing roles read and propose; only an admin approves. Nothing is spent or sent."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_ads.models import AdExportRecord
from gtm.modules.marketing_assets.links import slug
from gtm.modules.marketing_assets.service import require_marketing
from gtm.modules.marketing_briefs.budget_models import BudgetMoveRecord
from gtm.modules.marketing_briefs.budget_schemas import MarketingBudgetMove, MarketingBudgetMoveList, MarketingBudgetMoveWrite, MarketingSpendList, MarketingSpendRow
from gtm.modules.marketing_briefs.campaign_models import CampaignRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable

RULE = "An ad row belongs to a campaign when the slug of its ad campaign name equals, or contains, the campaign's key or the slug of its name; rows outside the campaign's dates are left out. The newest export wins where exports overlap."


def _day(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


async def _rows(session: AsyncSession) -> dict[tuple, dict]:
    """Every ad row once: the later upload wins where two exports cover the same platform, campaign, day and currency."""
    seen: dict[tuple, dict] = {}
    for export in (await session.scalars(select(AdExportRecord).order_by(AdExportRecord.created_at.asc()))).all():
        for row in export.rows or []:
            seen[(export.platform, row.get("campaign"), row.get("date"), row.get("date_end"), row.get("currency"))] = row
    return seen


def _matches(campaign: CampaignRecord, name: str | None) -> bool:
    ad = slug(name or "")
    keys = {k for k in (campaign.campaign_key, slug(campaign.name)) if k}
    return bool(ad) and any(ad == k or k in ad for k in keys)


async def spend(session: AsyncSession, actor: Actor) -> MarketingSpendList:
    require_marketing(actor)
    rows = await _rows(session)
    out: list[MarketingSpendRow] = []
    for c in (await session.scalars(select(CampaignRecord).order_by(CampaignRecord.created_at.desc()))).all():
        total, others, matched, latest = Decimal(0), set(), 0, None
        for row in rows.values():
            if not _matches(c, row.get("campaign")):
                continue
            start = _day(row.get("date"))
            if start and ((c.starts_on and start < c.starts_on) or (c.ends_on and start > c.ends_on)):
                continue
            matched += 1
            latest = max(filter(None, [latest, _day(row.get("date_end")) or start]), default=latest)
            cur = (row.get("currency") or "").upper()
            if cur == c.currency.upper():
                total += Decimal(str(row.get("spend") or 0))
            else:
                others.add(cur or "unknown")
        spent = total if matched and (total or not others) else None
        remaining = c.budget_cap - spent if (c.budget_cap is not None and spent is not None) else None
        out.append(MarketingSpendRow(
            campaign_id=c.id, name=c.name, currency=c.currency, budget_cap=c.budget_cap, spent=spent, remaining=remaining,
            percent_used=round(float(spent / c.budget_cap) * 100, 1) if (spent is not None and c.budget_cap) else None,
            over_cap=bool(remaining is not None and remaining < 0), other_currencies=sorted(others), matched_rows=matched, latest_export_to=latest.isoformat() if latest else None,
        ))  # fmt: skip
    return MarketingSpendList(items=out, rule=RULE)


async def _view(session: AsyncSession, row: BudgetMoveRecord) -> MarketingBudgetMove:
    names = {c.id: c.name for c in (await session.scalars(select(CampaignRecord).where(CampaignRecord.id.in_([row.from_campaign_id, row.to_campaign_id])))).all()}
    return MarketingBudgetMove(
        id=row.id, from_campaign_id=row.from_campaign_id, from_name=names.get(row.from_campaign_id, ""), to_campaign_id=row.to_campaign_id, to_name=names.get(row.to_campaign_id, ""),
        amount=row.amount, currency=row.currency, reason=row.reason, status=row.status, proposed_by_id=row.proposed_by_id, decided_at=row.decided_at, created_at=row.created_at,
    )  # fmt: skip


async def moves(session: AsyncSession, actor: Actor) -> MarketingBudgetMoveList:
    require_marketing(actor)
    rows = (await session.scalars(select(BudgetMoveRecord).order_by(BudgetMoveRecord.created_at.desc()).limit(200))).all()
    return MarketingBudgetMoveList(items=[await _view(session, r) for r in rows])


async def propose(session: AsyncSession, actor: Actor, body: MarketingBudgetMoveWrite) -> MarketingBudgetMove:
    require_marketing(actor)
    if body.from_campaign_id == body.to_campaign_id:
        raise Unprocessable("Pick two different campaigns.")
    source, target = await session.get(CampaignRecord, body.from_campaign_id), await session.get(CampaignRecord, body.to_campaign_id)
    if source is None or target is None:
        raise NotFound("One of those campaigns doesn't exist.")
    if source.currency != target.currency:
        raise Unprocessable("Both campaigns must use the same currency.")
    row = BudgetMoveRecord(id=uuid.uuid4(), from_campaign_id=source.id, to_campaign_id=target.id, amount=body.amount, currency=source.currency, reason=(body.reason or "").strip() or None, proposed_by_id=actor.user_id)
    session.add(row)
    await session.commit()
    return await _view(session, row)


async def _open(session: AsyncSession, move_id: uuid.UUID) -> BudgetMoveRecord:
    row = await session.get(BudgetMoveRecord, move_id)
    if row is None:
        raise NotFound("No such budget move.")
    if row.status != "proposed":
        raise Conflict(f"This move is already {row.status}.")
    return row


async def approve(session: AsyncSession, actor: Actor, move_id: uuid.UUID) -> MarketingBudgetMove:
    """Admins only. Takes the amount off one cap and puts it on the other; refused when either cap is missing, or the first would fall below what it has spent."""
    require_marketing(actor)
    if not actor.is_admin:
        raise Forbidden("Only an admin approves a budget move.")
    row = await _open(session, move_id)
    source, target = await session.get(CampaignRecord, row.from_campaign_id), await session.get(CampaignRecord, row.to_campaign_id)
    if source.budget_cap is None or target.budget_cap is None:
        raise Unprocessable("Both campaigns need a budget cap first.")
    if source.budget_cap - row.amount < 0:
        raise Unprocessable("That is more than the first campaign's cap.")
    seen = next((s for s in (await spend(session, actor)).items if s.campaign_id == source.id), None)
    if seen and seen.spent is not None and source.budget_cap - row.amount < seen.spent:
        raise Unprocessable("The first campaign has already spent more than its cap would be after this move.")
    source.budget_cap -= row.amount
    target.budget_cap += row.amount
    row.from_cap_after, row.to_cap_after = source.budget_cap, target.budget_cap
    row.status, row.decided_by_id, row.decided_at = "approved", actor.user_id, datetime.now(UTC)
    await session.commit()
    return await _view(session, row)


async def drop(session: AsyncSession, actor: Actor, move_id: uuid.UUID) -> MarketingBudgetMove:
    require_marketing(actor)
    row = await _open(session, move_id)
    row.status, row.decided_by_id, row.decided_at = "dropped", actor.user_id, datetime.now(UTC)
    await session.commit()
    return await _view(session, row)
