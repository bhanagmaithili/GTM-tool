"""Briefs: add, list, change, turn into a task. Marketing roles and admins only, checked here so every route is covered. Nothing here sends."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_assets.schemas import MarketingAssetWrite
from gtm.modules.marketing_assets.service import create as create_asset
from gtm.modules.marketing_assets.service import campaign_key, require_marketing
from gtm.modules.marketing_briefs.models import BriefRecord
from gtm.modules.marketing_briefs.schemas import MarketingBrief, MarketingBriefList, MarketingBriefTask, MarketingBriefUpdate, MarketingBriefWrite
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

TEXT = ("program", "channel", "goal", "audience")


def _tidy(value: str | None) -> str | None:
    return " ".join(value.split()) or None if value else None


def _long(value: str | None) -> str | None:
    return (value or "").strip() or None


async def view(session: AsyncSession, row: BriefRecord) -> MarketingBrief:
    out = MarketingBrief.model_validate(row, from_attributes=True)
    if row.asset_id:
        out.asset_title = await session.scalar(select(AssetRecord.title).where(AssetRecord.id == row.asset_id))
    return out


async def get(session: AsyncSession, brief_id: uuid.UUID) -> BriefRecord:
    row = await session.get(BriefRecord, brief_id)
    if row is None:
        raise NotFound("No such brief.")
    return row


async def _asset(session: AsyncSession, asset_id: uuid.UUID) -> None:
    if await session.scalar(select(AssetRecord.id).where(AssetRecord.id == asset_id)) is None:
        raise NotFound("That asset doesn't exist.")


async def listing(session: AsyncSession, actor: Actor, status: str | None = None) -> MarketingBriefList:
    require_marketing(actor)
    query = select(BriefRecord).order_by(BriefRecord.due_on.asc().nulls_last(), BriefRecord.created_at.desc())
    if status:
        query = query.where(BriefRecord.status == status)
    return MarketingBriefList(items=[await view(session, row) for row in (await session.scalars(query)).all()])


async def detail(session: AsyncSession, actor: Actor, brief_id: uuid.UUID) -> MarketingBrief:
    require_marketing(actor)
    return await view(session, await get(session, brief_id))


async def create(session: AsyncSession, actor: Actor, body: MarketingBriefWrite) -> MarketingBrief:
    require_marketing(actor)
    title = " ".join(body.title.split())
    if not title:
        raise Unprocessable("Give the brief a title.")
    asset_id = body.asset_id
    if asset_id:
        await _asset(session, asset_id)
    elif body.asset_kind:  # a draft asset record, made in the same step, that the brief then points at
        asset = await create_asset(session, actor, MarketingAssetWrite(title=title, kind=body.asset_kind, channel=body.channel, program=body.program, campaign_id=body.campaign_id, owner_id=body.owner_id or actor.user_id))
        asset_id = asset.id
    await campaign_key(session, body.campaign_id)
    row = BriefRecord(
        id=uuid.uuid4(), title=title, asset_id=asset_id, campaign_id=body.campaign_id, due_on=body.due_on, owner_id=body.owner_id or actor.user_id, status=body.status, source=body.source,
        source_ref=_tidy(body.source_ref), created_by_id=actor.user_id, program=_tidy(body.program), channel=_tidy(body.channel), goal=_long(body.goal), audience=_long(body.audience),
    )  # fmt: skip
    session.add(row)
    await session.commit()
    return await view(session, row)


async def update(session: AsyncSession, actor: Actor, brief_id: uuid.UUID, body: MarketingBriefUpdate) -> MarketingBrief:
    require_marketing(actor)
    row = await get(session, brief_id)
    sent = body.model_fields_set
    if "title" in sent and body.title is not None:
        row.title = " ".join(body.title.split()) or row.title
    if "status" in sent and body.status is not None:
        row.status = body.status
    for name in ("program", "channel"):
        if name in sent:
            setattr(row, name, _tidy(getattr(body, name)))
    for name in ("goal", "audience"):
        if name in sent:
            setattr(row, name, _long(getattr(body, name)))
    if "due_on" in sent:
        row.due_on = body.due_on
    if "owner_id" in sent:
        row.owner_id = body.owner_id
    if "campaign_id" in sent:
        await campaign_key(session, body.campaign_id)
        row.campaign_id = body.campaign_id
    if "asset_id" in sent:
        if body.asset_id:
            await _asset(session, body.asset_id)
        row.asset_id = body.asset_id
    row.updated_at = datetime.now(UTC)
    await session.commit()
    return await view(session, row)


async def make_task(session: AsyncSession, actor: Actor, brief_id: uuid.UUID) -> MarketingBriefTask:
    """One Marketing task for the brief, with its program, channel, owner and due date. A second ask is refused, not doubled."""
    require_marketing(actor)
    row = await get(session, brief_id)
    if row.task_id:
        raise Conflict("This brief already has a task.")
    task_id, now = uuid.uuid4(), utc_now_naive()
    due = datetime(row.due_on.year, row.due_on.month, row.due_on.day) if row.due_on else None
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=row.title, description=row.goal, status="open", priority="medium", source="manual",
        due_at=due, assigned_to_id=row.owner_id or actor.user_id, created_by_id=actor.user_id, program=row.program, channel=row.channel, created_at=now, updated_at=now,
        workspace=workspace.MARKETING,
    ))  # fmt: skip
    row.task_id = task_id
    await session.commit()
    return MarketingBriefTask(brief_id=row.id, task_id=task_id)
