"""Toward an ad platform (B15-4, B15-5): make an approved campaign as a DRAFT, write an approved budget cap only after a person confirms, read the status back.

Both writes are OFF until an admin turns them on (the switches live in the Marketing settings map), every step is logged in ``marketing_ad_actions``, and the client behind them is the stand-in in
``ads_client`` until a real one is registered. A person always makes a campaign live on the platform: this never does. Marketing roles and admins only.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.service import require_marketing
from gtm.modules.marketing_briefs import campaign_pieces, campaign_service
from gtm.modules.marketing_briefs.ads_client import AdsError, client_for
from gtm.modules.marketing_briefs.ads_models import AdActionRecord as Action
from gtm.modules.marketing_briefs.ads_schemas import MarketingAdAction, MarketingAdActionList, MarketingAdStatus, MarketingAdSwitches, MarketingAdSwitchesChange
from gtm.modules.marketing_briefs.budget_models import BudgetMoveRecord
from gtm.modules.marketing_briefs.campaign_models import CampaignRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

KEY = "paid_media_ads"


async def switches(session: AsyncSession) -> MarketingAdSwitches:
    raw = dict(((await load_settings(session)).event_sweeps or {}).get(KEY) or {})
    return MarketingAdSwitches(create_draft=bool(raw.get("create_draft")), budget_write=bool(raw.get("budget_write")))


async def save_switches(session: AsyncSession, actor: Actor, change: MarketingAdSwitchesChange) -> MarketingAdSwitches:
    if not actor.is_admin:
        raise Forbidden("Only an admin turns the ad platform steps on or off.")
    row = await load_settings(session)
    stored = dict(row.event_sweeps or {})
    now = dict(stored.get(KEY) or {})
    for name in ("create_draft", "budget_write"):
        value = getattr(change, name)
        if value is not None:
            now[name] = bool(value)
    stored[KEY] = now
    row.event_sweeps = stored
    await session.commit()
    return await switches(session)


async def _view(session: AsyncSession, rows: list[Action]) -> list[MarketingAdAction]:
    ids = {i for r in rows for i in (r.requested_by_id, r.confirmed_by_id) if i}
    names = {u.id: u.name for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    ref = lambda i: PersonRef(id=i, name=names.get(i, "")) if i else None  # noqa: E731
    return [
        MarketingAdAction(id=r.id, kind=r.kind, campaign_id=r.campaign_id, budget_move_id=r.budget_move_id, new_cap=r.new_cap, state=r.state, requested_by=ref(r.requested_by_id),
                          confirmed_by=ref(r.confirmed_by_id), confirmed_at=r.confirmed_at, note=r.note, created_at=r.created_at)
        for r in rows
    ]  # fmt: skip


async def actions(session: AsyncSession, actor: Actor, campaign_id: uuid.UUID) -> MarketingAdActionList:
    require_marketing(actor)
    await campaign_service.get(session, campaign_id)
    rows = (await session.scalars(select(Action).where(Action.campaign_id == campaign_id).order_by(Action.created_at.desc()))).all()
    return MarketingAdActionList(items=await _view(session, list(rows)))


def _on_platform(campaign: CampaignRecord) -> None:
    if not (campaign.ad_platform and campaign.ad_account_id):
        raise Unprocessable("Give the campaign its ad platform and ad account first.")


async def create_draft(session: AsyncSession, actor: Actor, campaign_id: uuid.UUID) -> MarketingAdAction:
    """Makes the campaign on the platform as a DRAFT. Needs: the step switched on, a platform and account, a budget cap, and every linked Ad copy piece approved."""
    require_marketing(actor)
    if not (await switches(session)).create_draft:
        raise Conflict("Creating campaigns on the ad platform is switched off.")
    campaign = await campaign_service.get(session, campaign_id)
    _on_platform(campaign)
    if campaign.ad_external_id:
        raise Conflict("This campaign already exists on the platform.")
    if campaign.budget_cap is None:
        raise Unprocessable("Give the campaign a budget cap first: the platform needs a total budget.")
    pieces = await campaign_pieces.pieces_of(session, campaign.id)
    waiting = [p for p in pieces if p.status not in campaign_pieces.APPROVED]
    if not pieces or waiting:
        raise Unprocessable("Link Ad copy and get all of it approved first." if not pieces else f"{len(waiting)} of its Ad copy pieces are not approved yet.")
    ads = [{"title": p.title, "body": p.body, "link": p.link} for p in pieces]
    row = Action(id=uuid.uuid4(), kind="create_draft", campaign_id=campaign.id, state="requested", requested_by_id=actor.user_id, payload={"name": campaign.name, "total_budget": str(campaign.budget_cap), "currency": campaign.currency, "ads": len(ads)})
    session.add(row)
    try:
        made = await client_for(campaign.ad_platform).create_draft_campaign(campaign.ad_account_id, campaign.name, campaign.budget_cap, campaign.currency, ads)
    except AdsError as error:
        row.state, row.note = "failed", str(error)
    else:
        row.state, row.result = "done", {k: str(v) for k, v in made.items()}
        campaign.ad_external_id, campaign.ad_status, campaign.ad_status_at = str(made["id"]), str(made.get("status") or "draft"), datetime.now(UTC)
    await session.commit()
    return (await _view(session, [row]))[0]


async def request_budget_cap(session: AsyncSession, actor: Actor, move_id: uuid.UUID) -> MarketingAdActionList:
    """Asks to write an APPROVED budget move's new caps to the platform. Nothing is written until a person confirms each one."""
    require_marketing(actor)
    if not (await switches(session)).budget_write:
        raise Conflict("Writing budgets to the ad platform is switched off.")
    move = await session.get(BudgetMoveRecord, move_id)
    if move is None:
        raise NotFound("No such budget move.")
    if move.status != "approved":
        raise Unprocessable("Only an approved budget move can be written to the platform.")
    made: list[Action] = []
    for campaign_id in (move.from_campaign_id, move.to_campaign_id):
        campaign = await campaign_service.get(session, campaign_id)
        if not (campaign.ad_external_id and campaign.ad_platform and campaign.ad_account_id and campaign.budget_cap is not None):
            continue  # not on a platform: its CRM cap changed when the move was approved, and there is nothing to write
        if await session.scalar(select(Action.id).where(Action.kind == "budget_cap", Action.budget_move_id == move.id, Action.campaign_id == campaign.id, Action.state.in_(("requested", "done")))):
            continue
        row = Action(id=uuid.uuid4(), kind="budget_cap", campaign_id=campaign.id, budget_move_id=move.id, new_cap=campaign.budget_cap, state="requested", requested_by_id=actor.user_id, payload={"currency": campaign.currency})
        session.add(row)
        made.append(row)
    if not made:
        raise Unprocessable("Neither campaign in this move is on an ad platform, or it has already been asked for.")
    await session.commit()
    return MarketingAdActionList(items=await _view(session, made))


async def _open_action(session: AsyncSession, action_id: uuid.UUID) -> Action:
    row = await session.get(Action, action_id)
    if row is None:
        raise NotFound("No such step.")
    if row.state != "requested":
        raise Conflict("That step has already been dealt with.")
    return row


async def confirm(session: AsyncSession, actor: Actor, action_id: uuid.UUID) -> MarketingAdAction:
    """A person confirms a waiting budget write: only then does it reach the platform. The person who asked cannot confirm their own, unless an admin."""
    require_marketing(actor)
    if not (await switches(session)).budget_write:
        raise Conflict("Writing budgets to the ad platform is switched off.")
    row = await _open_action(session, action_id)
    if row.kind != "budget_cap":
        raise Unprocessable("Only a budget write waits for a confirmation.")
    if row.requested_by_id == actor.user_id and not actor.is_admin:
        raise Forbidden("Someone else confirms a budget write you asked for.")
    campaign = await campaign_service.get(session, row.campaign_id)
    row.confirmed_by_id, row.confirmed_at = actor.user_id, datetime.now(UTC)
    try:
        answer = await client_for(campaign.ad_platform or "").set_total_budget(campaign.ad_account_id or "", campaign.ad_external_id or "", Decimal(row.new_cap or 0), campaign.currency)
    except AdsError as error:
        row.state, row.note = "failed", str(error)
    else:
        row.state, row.result = "done", {k: str(v) for k, v in answer.items()}
    await session.commit()
    return (await _view(session, [row]))[0]


async def cancel(session: AsyncSession, actor: Actor, action_id: uuid.UUID) -> MarketingAdAction:
    require_marketing(actor)
    row = await _open_action(session, action_id)
    row.state, row.note = "cancelled", "A person cancelled it before it was written."
    await session.commit()
    return (await _view(session, [row]))[0]


async def refresh_status(session: AsyncSession, actor: Actor, campaign_id: uuid.UUID) -> MarketingAdStatus:
    """Reads the campaign's status back from the platform (the Refresh button). A read, so it works whatever the switches say."""
    require_marketing(actor)
    campaign = await campaign_service.get(session, campaign_id)
    _on_platform(campaign)
    if not campaign.ad_external_id:
        raise Unprocessable("This campaign is not on the platform yet.")
    return await read_back(session, campaign)


async def read_back(session: AsyncSession, campaign: CampaignRecord) -> MarketingAdStatus:
    try:
        campaign.ad_status = await client_for(campaign.ad_platform or "").campaign_status(campaign.ad_account_id or "", campaign.ad_external_id or "")
    except AdsError as error:
        raise Unprocessable(str(error)) from error
    campaign.ad_status_at = datetime.now(UTC)
    await session.commit()
    return MarketingAdStatus(campaign_id=campaign.id, ad_status=campaign.ad_status, ad_status_at=campaign.ad_status_at)


async def refresh_all(session: AsyncSession) -> int:
    """For the hourly job once a real client exists (not scheduled today): reads every campaign on a platform back. Returns how many were read."""
    done = 0
    for campaign in (await session.scalars(select(CampaignRecord).where(CampaignRecord.ad_external_id.is_not(None), CampaignRecord.ad_platform.is_not(None)))).all():
        try:
            await read_back(session, campaign)
            done += 1
        except Unprocessable:
            continue
    return done
