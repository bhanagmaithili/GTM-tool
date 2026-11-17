"""Marketing assets: add, list, change. Marketing roles and admins only, checked here so every route is covered."""
from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_briefs.campaign_models import CampaignRecord
from gtm.modules.marketing_assets.schemas import MarketingAsset, MarketingAssetList, MarketingAssetUpdate, MarketingAssetWrite
from gtm.modules.marketing_assets.vocabulary import ENTITY
from gtm.platform import picklists
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import MARKETING_ROLES

TEXT_FIELDS = ("channel", "program", "campaign", "author_name", "utm_source", "utm_medium", "utm_campaign", "utm_content")


def require_marketing(actor: Actor) -> None:
    if not (actor.is_admin or actor.role in MARKETING_ROLES):
        raise Forbidden("Marketing assets are for the marketing team and admins.")


def slug(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")[:120]


def _tidy(value: str | None) -> str | None:
    return " ".join(value.split()) or None if value else None


async def _kind(session: AsyncSession, kind: str) -> str:
    kind = kind.strip()
    if kind not in {option.value for option in await picklists.options(session, ENTITY, "kind")}:
        raise Unprocessable("Pick one of the kinds in the list.")
    return kind


async def _unique_key(session: AsyncSession, base: str) -> str:
    key, n = base, 2
    while await session.scalar(select(AssetRecord.id).where(AssetRecord.asset_key == key)):
        key, n = f"{base[:110]}-{n}", n + 1
    return key


async def campaign_key(session: AsyncSession, campaign_id: uuid.UUID | None) -> str | None:
    """The key of a campaign record (404 when it doesn't exist); an asset in a campaign takes it as its campaign, so its tracked link and its leads carry it."""
    if campaign_id is None:
        return None
    key = await session.scalar(select(CampaignRecord.campaign_key).where(CampaignRecord.id == campaign_id))
    if key is None:
        raise NotFound("That campaign doesn't exist.")
    return key


async def _check_url(session: AsyncSession, url: str | None, own: uuid.UUID | None = None) -> str | None:
    url = (url or "").strip() or None
    if url and (taken := await session.scalar(select(AssetRecord.id).where(AssetRecord.url == url))) and taken != own:
        raise Conflict("Another asset already has this address.")
    return url


async def find_by_address(session: AsyncSession, url: str | None) -> AssetRecord | None:
    """The ONE asset that already has this page address (same host and path: http/https, www, a trailing slash and a query do not matter), else None. Mark as posted attaches to it instead of making a second one."""
    from gtm.modules.marketing_assets import metrics_parse as mp

    key = mp.normalise_url(url)
    if key is None:
        return None
    hits = [a for a in (await session.scalars(select(AssetRecord).where(AssetRecord.url.is_not(None)))).all() if mp.normalise_url(a.url) == key]
    return hits[0] if len(hits) == 1 else None


def view(row: AssetRecord) -> MarketingAsset:
    return MarketingAsset.model_validate(row, from_attributes=True)


async def get(session: AsyncSession, asset_id: uuid.UUID) -> AssetRecord:
    row = await session.get(AssetRecord, asset_id)
    if row is None:
        raise NotFound("No such asset.")
    return row


async def listing(session: AsyncSession, actor: Actor, kind: str | None = None) -> MarketingAssetList:
    require_marketing(actor)
    query = select(AssetRecord).order_by(AssetRecord.created_at.desc())
    if kind:
        query = query.where(AssetRecord.kind == kind)
    rows = (await session.scalars(query)).all()
    return MarketingAssetList(items=[view(row) for row in rows], kinds=await picklists.options(session, ENTITY, "kind"))


async def detail(session: AsyncSession, actor: Actor, asset_id: uuid.UUID) -> MarketingAsset:
    require_marketing(actor)
    return view(await get(session, asset_id))


async def create(session: AsyncSession, actor: Actor, body: MarketingAssetWrite) -> MarketingAsset:
    require_marketing(actor)
    title = " ".join(body.title.split())
    if not title:
        raise Unprocessable("Give the asset a title.")
    base = slug(body.asset_key) or slug(title)
    if not base:
        raise Unprocessable("The asset key needs letters or numbers.")
    if body.asset_key and slug(body.asset_key) and await session.scalar(select(AssetRecord.id).where(AssetRecord.asset_key == base)):
        raise Conflict("Another asset already has this key.")
    key = await campaign_key(session, body.campaign_id)
    row = AssetRecord(
        id=uuid.uuid4(), campaign_id=body.campaign_id, asset_key=await _unique_key(session, base), title=title, kind=await _kind(session, body.kind), url=await _check_url(session, body.url),
        owner_id=body.owner_id, author_id=body.author_id, status=_tidy(body.status) or "draft", posted_at=body.posted_at, created_by_id=actor.user_id,
        **{name: _tidy(getattr(body, name)) for name in TEXT_FIELDS},
    )  # fmt: skip
    if key and not row.campaign:
        row.campaign = key
    session.add(row)
    await session.commit()
    return view(row)


async def update(session: AsyncSession, actor: Actor, asset_id: uuid.UUID, body: MarketingAssetUpdate) -> MarketingAsset:
    require_marketing(actor)
    row = await get(session, asset_id)
    sent = body.model_fields_set
    if "title" in sent and body.title is not None:
        row.title = " ".join(body.title.split()) or row.title
    if "kind" in sent and body.kind is not None:
        row.kind = await _kind(session, body.kind)
    if "asset_key" in sent and body.asset_key is not None:
        key = slug(body.asset_key)
        if not key:
            raise Unprocessable("The asset key needs letters or numbers.")
        if key != row.asset_key and await session.scalar(select(AssetRecord.id).where(AssetRecord.asset_key == key)):
            raise Conflict("Another asset already has this key.")
        row.asset_key = key
    if "url" in sent:
        row.url = await _check_url(session, body.url, row.id)
    if "status" in sent and body.status is not None:
        row.status = _tidy(body.status) or row.status
    for name in TEXT_FIELDS:
        if name in sent:
            setattr(row, name, _tidy(getattr(body, name)))
    if "campaign_id" in sent:
        key = await campaign_key(session, body.campaign_id)
        row.campaign_id = body.campaign_id
        if key and not row.campaign:
            row.campaign = key
    for name in ("owner_id", "author_id", "posted_at"):
        if name in sent:
            setattr(row, name, getattr(body, name))
    row.updated_at = datetime.now(UTC)
    await session.commit()
    return view(row)
