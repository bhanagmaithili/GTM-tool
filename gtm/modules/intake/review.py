"""The matched-lead view: a status chip and deal on the inbox row, and the snapshot Review shows before anyone decides. Read only."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake import account_state
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.review_schemas import Blocker, DealView, LeadSays, MatchState, PersonFacts, ReviewSnapshot
from gtm.modules.accounts.engagement import TOUCHES
from gtm.modules.intake.nudge import _activities
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.identity import UserRecord
from gtm.platform.errors import NotFound


def _label(value: str | None) -> str | None:
    return value.replace("_", " ").strip().capitalize() if value else None


def view(state: account_state.State) -> MatchState:
    blocker = state.blocker()
    return MatchState(
        account_id=state.account_id, account_name=state.account_name, account_status=state.status, account_status_label=_label(state.status), account_marketing=state.marketing, prospect_id=state.prospect_id,
        prospect_name=state.prospect_name, owner=state.owner, sdr=state.sdr, dnd=state.dnd or state.prospect_dnd, on_hold=state.on_hold, hold_by=state.hold_by, campaign=state.campaign,
        campaign_step=state.campaign_step, campaign_status=state.campaign_status, blocker=Blocker(code=blocker[0], words=blocker[1]) if blocker else None,
        deals=[DealView(id=d.id, name=d.name, stage=d.stage, stage_label=_label(d.stage) or d.stage, owner=d.owner, value=d.value, last_activity_at=d.last_activity_at) for d in state.deals],
    )  # fmt: skip


async def attach(session: AsyncSession, items: list, *, approver: bool) -> None:
    """Add the state to each waiting lead that matches an account or person, in one batch, and only for a lead approver: everyone else keeps the plain chips (no deal value, hold, owner detail or campaign)."""
    waiting = [i for i in items if approver and i.status == "pending" and (i.account or i.prospect)]
    if not waiting:
        return
    rows = list((await session.scalars(select(Lead).where(Lead.id.in_([i.id for i in waiting])))).all())
    try:
        async with session.begin_nested():
            states = await account_state.states_for(session, rows)
    except Exception:  # noqa: BLE001  a failed lookup leaves the rows as they were
        return
    for item in waiting:
        if item.id in states:
            item.state = view(states[item.id])


async def snapshot(session: AsyncSession, lead_id: uuid.UUID) -> ReviewSnapshot:
    lead = await session.get(Lead, lead_id)
    if lead is None:
        raise NotFound("That lead isn't in the inbox.")
    state = await account_state.of_lead(session, lead)
    person = await session.get(ProspectRecord, state.prospect_id) if state.prospect_id else None
    attribution = lead.attribution or {}
    touch = (await session.execute(select(_activities.c.created_at, _activities.c.type, _activities.c.created_by_id).where(_activities.c.contact_id == state.prospect_id, _activities.c.type.in_(TOUCHES)).order_by(_activities.c.created_at.desc()).limit(1))).first() if state.prospect_id else None
    toucher = await session.scalar(select(UserRecord.name).where(UserRecord.id == touch.created_by_id)) if touch is not None and touch.created_by_id else None
    return ReviewSnapshot(
        state=view(state), prospect=PersonFacts(name=state.prospect_name, title=getattr(person, "title", None), email=person.email if person else None) if person else None,
        lead=LeadSays(source=lead.channel, campaign=attribution.get("campaign") or attribution.get("utm_campaign"), form=lead.form, message=lead.message, received_at=lead.received_at),
        ae_assigned=bool(state.owner_id), sdr_assigned=bool(state.sdr_id),
        last_touch_at=touch.created_at if touch is not None else None, last_touch_kind=touch.type if touch is not None else None, last_touch_by=toucher,
    )  # fmt: skip
