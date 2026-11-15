"""What a partner user changes on a partner account (spec 46.4, 46.4a), and the sales deals it links to its partner.

Owners come from the partnerships team, never anyone without Partnerships. Unlike Sales, one person may be both AE and SDR here (Rakesh, 12 Nov). As in
Sales, the account's live partner deals take its new owners with it. The tags must be on their lists, which anyone in
Partnerships may extend in Settings. The sales account's own AE and SDR are never touched here.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import motion as motion_vocabulary
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.accounts.partner_vocabulary import ACTIVE, ENTITY, MOVED_TO_SALES, REASON_MIN, STATUSES, STOPPED
from gtm.modules.deals import partner_stages
from gtm.modules.deals.models import DealRecord as D
from gtm.modules.tasks import handover
from gtm.modules.partner_accounts.schemas import PartnerAccountChange, PartnerPerson, SalesDealLink
from gtm.platform import picklists, workspace
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord, capabilities_for


async def team(session: AsyncSession) -> list[PartnerPerson]:
    """Who may own a partner account or deal: everyone here who works in Partnerships."""
    people = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)).order_by(UserRecord.name))).all()
    return [PartnerPerson(id=p.id, name=p.name, role=p.role) for p in people if workspace.CAPABILITY in await capabilities_for(session, p.role, p.id)]


async def _row(session: AsyncSession, company_id: uuid.UUID) -> W:
    row = await session.scalar(select(W).where(W.company_id == company_id, W.workspace == workspace.PARTNER).with_for_update())
    if row is None or row.status == MOVED_TO_SALES:
        raise NotFound("That isn't a partner account.")
    return row


async def _allowed(session: AsyncSession, field: str, values: list[str]) -> list[str]:
    offered = {option.value for option in await picklists.options(session, ENTITY, field)}
    unknown = [value for value in values if value not in offered]
    if unknown:
        raise Unprocessable(f"{', '.join(unknown)} isn't on the list. Add it in Settings > Fields & options > Partnerships first.")
    return list(dict.fromkeys(values))


async def change(session: AsyncSession, company_id: uuid.UUID, body: PartnerAccountChange, now: datetime, by: uuid.UUID | None = None) -> None:
    row = await _row(session, company_id)
    ae = None if body.clear_ae else body.ae_id or row.ae_id
    sdr = None if body.clear_sdr else body.sdr_id or row.sdr_id
    on_team = {person.id for person in await team(session)}
    for picked in {body.ae_id, body.sdr_id} - {None}:
        if picked not in on_team:
            raise Unprocessable("Partner accounts are owned by the partnerships team. Pick someone who works in Partnerships.")
    if body.partner_types is not None:
        row.partner_types = await _allowed(session, "partner_type", body.partner_types)
    if body.platforms is not None:
        row.platforms = await _allowed(session, "platforms", body.platforms)
    if body.motion in motion_vocabulary.motions_for(workspace.PARTNER) and by is not None and row.motion != body.motion:
        # A person's change: history, and it stays (a later sourcing result never overwrites it).
        company = await session.get(AccountRecord, company_id)
        if company is not None:
            await motion_vocabulary.set_motion(session, company, workspace.PARTNER, body.motion, by, "Changed on the partner account")
    for name, field in (("tier", "tier"), ("motion", "motion"), ("source", "source")):
        value = getattr(body, name)
        if value is not None and not (name == "motion" and value in motion_vocabulary.motions_for(workspace.PARTNER) and by is not None):
            setattr(row, name, (await _allowed(session, field, [value]))[0] if value else None)
    if body.status is not None:
        status = body.status.strip() or ACTIVE
        if status not in STATUSES:
            raise Unprocessable(f"Status is one of {', '.join(STATUSES.values())}.")
        reason = (body.status_reason if body.status_reason is not None else row.status_reason or "").strip()
        if status in STOPPED and len(reason) < REASON_MIN:
            raise Unprocessable(f"Say why it's {STATUSES[status]} (at least {REASON_MIN} characters): the reason stays with the account.")
        # Nothing else writes this: an event never overwrites what a person decided (generic rule).
        row.status, row.status_reason = (None if status == ACTIVE else status), (reason or None) if status in STOPPED else None
    elif body.status_reason is not None:
        row.status_reason = body.status_reason.strip() or None
    moved = (ae, sdr) != (row.ae_id, row.sdr_id)
    # Spec 53.4: the open tasks the last partner owners had on the account go to the new ones.
    # Someone who still holds the other seat (AE and SDR may be one person) keeps their tasks.
    for previous, new in ((row.ae_id, ae), (row.sdr_id, sdr)):
        if previous in (ae, sdr):
            continue
        await handover.follow_account_owner(session, company_id, previous, new, now, by_prospect=False)
    row.ae_id, row.sdr_id, row.updated_at = ae, sdr, now
    if moved:
        # 45.5 inside Partnerships: the account's live partner deals have the same AE and SDR.
        closed = [stage["id"] for stage in partner_stages.DEFAULT_STAGES if stage.get("group") != "active"]
        await session.execute(
            update(D).where(D.company_id == company_id, D.workspace == workspace.PARTNER, D.deleted_at.is_(None), D.stage.not_in(closed))
            .values(assigned_to_id=ae, sdr_id=sdr, updated_at=now).execution_options(synchronize_session=False, **workspace.ALL_WORKSPACES)
        )  # fmt: skip


async def link(session: AsyncSession, company_id: uuid.UUID, body: SalesDealLink, now: datetime) -> None:
    """Names this partner on a sales deal it brought in or helped with. A won or lost deal can be named too: it's history."""
    await _row(session, company_id)
    deal = await session.get(D, body.deal_id, execution_options=workspace.ALL_WORKSPACES)
    if deal is None or deal.deleted_at is not None or deal.workspace != workspace.SALES:
        raise Unprocessable("Pick a sales deal.")
    if deal.company_id == company_id:
        raise Unprocessable("That's the partner's own deal, not one it brought to Sales.")
    deal.source_partner_company_id, deal.partner_role, deal.updated_at = company_id, body.role, now


async def unlink(session: AsyncSession, company_id: uuid.UUID, deal_id: uuid.UUID, now: datetime) -> None:
    deal = await session.get(D, deal_id, execution_options=workspace.ALL_WORKSPACES)
    if deal is None or deal.source_partner_company_id != company_id:
        raise NotFound("That deal isn't linked to this partner.")
    deal.source_partner_company_id, deal.partner_role, deal.updated_at = None, None, now

