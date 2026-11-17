"""Campaigns: add, list, change, tracked link. Marketing roles and admins only, checked here so every route is covered. Nothing here sends or spends."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_assets.links import add_params, slug
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_assets.service import require_marketing
from gtm.modules.marketing_briefs.ads_models import CampaignPieceRecord
from gtm.modules.marketing_briefs.campaign_models import CampaignRecord
from gtm.modules.marketing_briefs.campaign_schemas import MarketingCampaign, MarketingCampaignLink, MarketingCampaignList, MarketingCampaignUpdate, MarketingCampaignWrite
from gtm.modules.marketing_briefs.models import BriefRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable


def _tidy(value: str | None) -> str | None:
    return " ".join(value.split()) or None if value else None


def _url(value: str | None) -> str | None:
    value = (value or "").strip() or None
    if value and not value.lower().startswith(("http://", "https://")):
        raise Unprocessable("The landing address must start with http:// or https://.")
    return value


def _dates(starts, ends) -> None:
    if starts and ends and ends < starts:
        raise Unprocessable("The end date is before the start date.")


def _paid(body) -> dict:
    """The paid-media fields of a write, tidied: tags and ids are single-spaced, empty text is nothing."""
    return {
        "program": _tidy(body.program), "audience_source": _tidy(body.audience_source), "audience_rule": (body.audience_rule or "").strip() or None, "audience_size": body.audience_size,
        "ad_platform": body.ad_platform, "ad_account_id": _tidy(body.ad_account_id),
    }


async def view(session: AsyncSession, row: CampaignRecord) -> MarketingCampaign:
    out = MarketingCampaign.model_validate(row, from_attributes=True)
    out.briefs = await session.scalar(select(func.count()).select_from(BriefRecord).where(BriefRecord.campaign_id == row.id)) or 0
    linked = (await session.execute(select(Piece.status).join(CampaignPieceRecord, CampaignPieceRecord.piece_id == Piece.id).where(CampaignPieceRecord.campaign_id == row.id))).scalars().all()
    out.ad_copy, out.ad_copy_approved = len(linked), sum(status in ("approved", "posted") for status in linked)
    out.assets = await session.scalar(select(func.count()).select_from(AssetRecord).where(AssetRecord.campaign_id == row.id)) or 0
    return out


async def get(session: AsyncSession, campaign_id: uuid.UUID) -> CampaignRecord:
    row = await session.get(CampaignRecord, campaign_id)
    if row is None:
        raise NotFound("No such campaign.")
    return row


async def listing(session: AsyncSession, actor: Actor) -> MarketingCampaignList:
    require_marketing(actor)
    rows = (await session.scalars(select(CampaignRecord).order_by(CampaignRecord.starts_on.desc().nulls_last(), CampaignRecord.created_at.desc()))).all()
    return MarketingCampaignList(items=[await view(session, row) for row in rows])


async def detail(session: AsyncSession, actor: Actor, campaign_id: uuid.UUID) -> MarketingCampaign:
    require_marketing(actor)
    return await view(session, await get(session, campaign_id))


async def _check_p5_cap(session: AsyncSession, program: str | None, status: str | None, this_id: uuid.UUID | None) -> None:
    """P5 (persona ads) campaigns are few on purpose: no more than the cap may be active or paused at once. Planned and done ones are not counted."""
    if (program or "").strip().upper() != "P5" or status not in ("active", "paused"):
        return
    from gtm.modules.marketing_briefs import ads_push  # here: ads_push reads campaigns too

    cap = (await ads_push.switches(session)).p5_campaign_cap
    query = select(func.count()).select_from(CampaignRecord).where(func.upper(func.trim(CampaignRecord.program)) == "P5", CampaignRecord.status.in_(("active", "paused")))
    if this_id is not None:
        query = query.where(CampaignRecord.id != this_id)
    if (await session.scalar(query) or 0) >= cap:
        raise Conflict(f"P5 already has {cap} campaigns active or paused, the most it may have. Finish or plan one of them first, or an admin can raise the limit.")


async def create(session: AsyncSession, actor: Actor, body: MarketingCampaignWrite) -> MarketingCampaign:
    require_marketing(actor)
    name = " ".join(body.name.split())
    key = slug(body.campaign_key) or slug(name)
    if not name or not key:
        raise Unprocessable("Give the campaign a name with letters or numbers.")
    if await session.scalar(select(CampaignRecord.id).where(CampaignRecord.campaign_key == key)):
        raise Conflict("Another campaign already has this key.")
    _dates(body.starts_on, body.ends_on)
    await _check_p5_cap(session, body.program, body.status, None)
    row = CampaignRecord(
        id=uuid.uuid4(), name=name, campaign_key=key, goal=(body.goal or "").strip() or None, budget_cap=body.budget_cap, currency=body.currency.upper(), starts_on=body.starts_on,
        ends_on=body.ends_on, owner_id=body.owner_id or actor.user_id, status=body.status, landing_url=_url(body.landing_url), utm_source=slug(body.utm_source) or None,
        utm_medium=slug(body.utm_medium) or None, created_by_id=actor.user_id,
        **_paid(body),
    )  # fmt: skip
    session.add(row)
    await session.commit()
    return await view(session, row)


async def update(session: AsyncSession, actor: Actor, campaign_id: uuid.UUID, body: MarketingCampaignUpdate) -> MarketingCampaign:
    require_marketing(actor)
    row = await get(session, campaign_id)
    sent = body.model_fields_set
    if row.ad_external_id or row.ad_status == "stand_in":
        # Once a draft exists the platform, its account and the currency are fixed: a budget would be written to the wrong account or in the wrong currency.
        paid_now = _paid(body)
        locked = {"ad_platform": row.ad_platform, "ad_account_id": row.ad_account_id}
        if any(name in sent and paid_now.get(name) != value for name, value in locked.items()) or ("currency" in sent and body.currency and body.currency.upper() != row.currency):
            raise Conflict("This campaign already has a draft on its ad platform, so its platform, account and currency can no longer change.")
    if "name" in sent and body.name is not None:
        row.name = _tidy(body.name) or row.name
    if "goal" in sent:
        row.goal = (body.goal or "").strip() or None
    for name in ("budget_cap", "starts_on", "ends_on", "owner_id"):
        if name in sent:
            setattr(row, name, getattr(body, name))
    if "currency" in sent and body.currency:
        row.currency = body.currency.upper()
    if "status" in sent and body.status is not None:
        row.status = body.status
    if "landing_url" in sent:
        row.landing_url = _url(body.landing_url)
    for name in ("utm_source", "utm_medium"):
        if name in sent:
            setattr(row, name, slug(getattr(body, name)) or None)
    paid = _paid(body)
    for name in sent & set(paid):
        setattr(row, name, paid[name])
    _dates(row.starts_on, row.ends_on)
    if sent & {"status", "program"}:
        await _check_p5_cap(session, row.program, row.status, row.id)
    row.updated_at = datetime.now(UTC)
    await session.commit()
    return await view(session, row)


async def tracked_link(session: AsyncSession, actor: Actor, campaign_id: uuid.UUID) -> MarketingCampaignLink:
    """The campaign's landing address with its tracking. Asking again gives the same link."""
    require_marketing(actor)
    row = await get(session, campaign_id)
    values = {"utm_source": row.utm_source or "campaign", "utm_medium": row.utm_medium or "marketing", "utm_campaign": row.campaign_key}
    link = add_params(row.landing_url, values) if row.landing_url else None
    return MarketingCampaignLink(campaign_id=row.id, link=link, reason=None if link else "Add the campaign's landing address first.", **values)
