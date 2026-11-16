"""How an event lead ends, and Convert to deal (Events E3).

An end status is a word from the admin's list (``lead_end_statuses`` in the events settings: converted to deal, not interested, no response, closed). It sits beside the
lead's outcome (demo scheduled, cold, no show), which is unchanged. A lead with an end status leaves the open views and stays under the Ended filter. Every change is a line in
the lead's history. Convert to deal makes (or links) the account's deal through the same fields the deal cycle uses when a meeting makes one; it never sends anything,
never creates an account or a person, and never guesses an owner: when it can't, it says why.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events import config
from gtm.modules.events import during_capture as capture
from gtm.modules.events import vocabulary as v
from gtm.modules.events.during_models import EventLeadDetailRecord
from gtm.modules.events.during_schemas import ConvertOut
from gtm.modules.events.models import EventRecord
from gtm.modules.deals.models import DealContactRecord, DealRecord, StageHistoryRecord
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.origin import source_of
from gtm.modules.intent.vocabulary import MQL_STAGE
from gtm.modules.intake import activity
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable

NO_ACCOUNT = "This lead isn't matched to a company in the CRM yet, so there is no account to put a deal on. Ask Sourcing or an AE to add the company, then convert it."
NO_MQL_STAGE = 'A converted event lead starts at the "Marketing Lead (MQL)" stage, and the deal stages in Settings have no such stage. Add it there, then convert the lead.'
NO_OWNER = "Nobody owns this company or the lead, so the deal would have no owner. Give the company an AE or SDR first."


async def statuses(session: AsyncSession) -> list[str]:
    return config.lead_end_statuses(await config.get(session))


def blocked_reason(lead: Lead, account: AccountRecord | None, det: EventLeadDetailRecord) -> str | None:
    """Why Convert to deal can't be used on this lead right now (checked again when it is used)."""
    if det.end_status == v.CONVERTED and det.deal_id:
        return None
    if account is None:
        return NO_ACCOUNT
    if not (account.assigned_to_id or account.sdr_id or lead.assigned_to_id):
        return NO_OWNER
    return None


async def _load(session: AsyncSession, event: EventRecord, lead_id: uuid.UUID) -> tuple[EventLeadDetailRecord, Lead]:
    det = await session.get(EventLeadDetailRecord, lead_id)
    lead = await session.get(Lead, lead_id, with_for_update=True)
    if det is None or lead is None or det.event_id != event.id:
        raise NotFound("That isn't a lead from this event.")
    return det, lead


async def set_end_status(
    session: AsyncSession, actor: Actor, event: EventRecord, lead_id: uuid.UUID, word: str | None
) -> None:
    """Set or clear the end status. "converted to deal" only comes from Convert to deal, and stays once it has a deal."""
    det, _lead = await _load(session, event, lead_id)
    word = " ".join((word or "").split()) or None
    if word is not None:
        allowed = {w.lower(): w for w in await statuses(session)}
        if word.lower() not in allowed:
            raise Unprocessable("That isn't one of the end statuses. Pick one from the list.")
        word = allowed[word.lower()]
    if word == v.CONVERTED:
        raise Unprocessable("Use Convert to deal: it makes the deal and sets this for you.")
    if det.end_status == v.CONVERTED and det.deal_id:
        raise Unprocessable('This lead already has its deal, so its end status stays "converted to deal".')
    if word == det.end_status:
        return
    before, now = det.end_status, datetime.now(UTC)
    det.end_status, det.end_status_at, det.end_status_by_id = (
        word,
        (now if word else None),
        (actor.user_id if word else None),
    )
    said = f"{actor.name} ended the lead: {word}." if word else f"{actor.name} reopened the lead (it was: {before})."
    await activity.record(
        session,
        lead_id,
        "event_end_status",
        said,
        actor_id=actor.user_id,
        detail={"event_id": str(event.id), "from": before, "to": word},
    )
    await session.commit()


async def _start_stage(session: AsyncSession) -> str:
    """The configured Marketing Lead (MQL) stage of the Sales pipeline: the known id when it is configured, else the stage whose label names it. Never an unconfigured id."""
    configured = (await deal_stages.load_for(session, workspace.SALES)).stages
    if any(stage.id == MQL_STAGE for stage in configured):
        return MQL_STAGE
    for stage in configured:
        if "(mql)" in stage.label.lower() or stage.label.strip().lower() in {"marketing lead", "marketing qualified lead"}:
            return stage.id
    raise Unprocessable(NO_MQL_STAGE)


async def _owner(session: AsyncSession, account: AccountRecord, lead: Lead) -> uuid.UUID | None:
    for user_id in (account.assigned_to_id, account.sdr_id, lead.assigned_to_id):
        if person := await capture._active(session, user_id):
            return person.id
    return None


async def convert_to_deal(session: AsyncSession, actor: Actor, event: EventRecord, lead_id: uuid.UUID) -> ConvertOut:
    """The lead's account gets a deal (or its open deal is used: one deal per account), the lead is linked to it and ended as "converted to deal". Twice gives the same deal."""
    workspace.scope(session, "sales")  # event leads are a Sales thing
    det, lead = await _load(session, event, lead_id)
    if det.end_status == v.CONVERTED and det.deal_id:
        linked = await session.get(DealRecord, det.deal_id)
        if linked is not None and linked.deleted_at is None:
            return ConvertOut(
                lead_id=lead_id, deal_id=linked.id, deal_name=linked.name, created=False, end_status=v.CONVERTED
            )
    account = (
        await session.get(AccountRecord, lead.account_id)
        if lead.account_id
        else await capture.match_account(session, lead.company_name, lead.domain)
    )
    if account is None or account.deleted_at is not None or account.merged_into_id is not None:
        raise Unprocessable(NO_ACCOUNT)
    now, created = datetime.now(UTC), False
    deal = await capture.open_deal(session, account.id)
    if deal is None:
        owner_id = await _owner(session, account, lead)
        if owner_id is None:
            raise Unprocessable(NO_OWNER)
        start_stage = await _start_stage(session)
        naive = now.replace(tzinfo=None)
        deal_id = uuid.uuid4()
        deal = DealRecord(id=deal_id, company_id=account.id, name=f"{account.name} - Beacon", pipeline_type="deal", workspace=det.workspace or "sales", stage=start_stage, is_marketing_lead=True, assigned_to_id=owner_id,
                          sdr_id=account.sdr_id, stage_entered_at=naive, days_in_stage=0, source=source_of(marketing=True, channel=lead.channel), email_cc_alias=f"deal-{deal_id.hex[:12]}",
                          tags=[], use_case=[], created_at=naive, updated_at=naive)  # fmt: skip
        session.add(deal)
        await session.flush()
        session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal.id, from_stage=None, to_stage=deal.stage, changed_by_id=actor.user_id, changed_at=naive,
                                       reason=f"Converted from a lead captured at {event.name}.", source="event_lead"))  # fmt: skip
        person = await session.get(ProspectRecord, lead.prospect_id) if lead.prospect_id else None
        if person is not None:
            session.add(
                DealContactRecord(
                    deal_id=deal.id,
                    contact_id=person.id,
                    role="Event lead",
                    added_at=naive,
                    added_by_user_id=actor.user_id,
                )
            )
        created = True
    before = det.end_status
    det.deal_id, det.end_status, det.end_status_at, det.end_status_by_id = deal.id, v.CONVERTED, now, actor.user_id
    where = f"made the deal {deal.name}" if created else f"linked the account's open deal {deal.name}"
    await activity.record(session, lead_id, "event_end_status", f"{actor.name} converted the lead: {where}.", actor_id=actor.user_id,
                          detail={"event_id": str(event.id), "from": before, "to": v.CONVERTED, "deal_id": str(deal.id), "created": created})  # fmt: skip
    await session.commit()
    return ConvertOut(lead_id=lead_id, deal_id=deal.id, deal_name=deal.name, created=created, end_status=v.CONVERTED)
