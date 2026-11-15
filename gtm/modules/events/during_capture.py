"""Event leads: quick capture, owner routing, touches (Events P5).

An event lead IS an inbound lead (channel ``events:<name>``), so the lead history, the pickup rules and the Marketing funnel all see it. This adds
a 1:1 sidecar and one rule: with the owner-routing switch ON the lead goes to the owner of the account it matches (SDR, else AE), else the event's
owner, never the rotation. Capture never writes an account, prospect or deal, and an open deal on the account is only linked (one deal per account).
Every history line is written inside a savepoint (``activity.record``), so a lead is never lost to a history problem.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.lifecycle import NOT_OPEN
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.events.during_models import EventDuringSettingsRecord, EventLeadDetailRecord
from gtm.modules.events.during_schemas import AccountMatch, CaptureIn, CaptureOut, TouchIn
from gtm.modules.events.models import EventRecord
from gtm.modules.intake import activity, service
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.schemas import LeadIn
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord

AGENT = "Event capture"
REASON_ACCOUNT, REASON_EVENT = "event_account_owner", "event_owner"


async def load_settings(session: AsyncSession) -> EventDuringSettingsRecord:
    row = await session.get(EventDuringSettingsRecord, 1)
    if row is None:
        row = EventDuringSettingsRecord(id=1, owner_routing_on=False)
        session.add(row)
        await session.flush()
    return row


async def save_settings(session: AsyncSession, actor: Actor, *, owner_routing_on: bool) -> EventDuringSettingsRecord:
    row = await load_settings(session)
    row.owner_routing_on, row.updated_by_id, row.updated_at = owner_routing_on, actor.user_id, datetime.now(UTC)
    await session.commit()
    return row


async def get_event(session: AsyncSession, event_id: uuid.UUID) -> EventRecord:
    event = await session.get(EventRecord, event_id)
    if event is None:
        raise NotFound("That event doesn't exist.")
    return event


def event_owner_id(event: EventRecord) -> uuid.UUID | None:
    """The event's owner (P1's owner_id), else whoever created it."""
    return getattr(event, "owner_id", None) or event.created_by_id


async def match_account(session: AsyncSession, company: str | None, domain: str | None) -> AccountRecord | None:
    """By domain, else by exact name (one match only). Never creates anything."""
    a = AccountRecord
    live = (a.deleted_at.is_(None), a.merged_into_id.is_(None))
    if domain:
        found = await session.scalar(select(a).where(a.domain == domain, *live).limit(1))
        if found is not None:
            return found
    name = " ".join((company or "").split()).lower()
    if name:
        rows = (await session.scalars(select(a).where(func.lower(a.name) == name, *live).limit(2))).all()
        if len(rows) == 1:
            return rows[0]
    return None


async def open_deal(session: AsyncSession, account_id: uuid.UUID) -> DealRecord | None:
    d = DealRecord
    return await session.scalar(select(d).where(d.company_id == account_id, d.deleted_at.is_(None), d.stage.not_in(NOT_OPEN)).order_by(d.created_at.desc()).limit(1))


async def _name(session: AsyncSession, user_id: uuid.UUID | None) -> str | None:
    return await session.scalar(select(UserRecord.name).where(UserRecord.id == user_id)) if user_id else None


async def account_match(session: AsyncSession, account: AccountRecord | None) -> AccountMatch | None:
    if account is None:
        return None
    deal = await open_deal(session, account.id)
    return AccountMatch(id=account.id, name=account.name, owner=await _name(session, account.sdr_id or account.assigned_to_id),
                        open_deal_id=deal.id if deal else None, open_deal_name=deal.name if deal else None, open_deal_stage=deal.stage if deal else None)  # fmt: skip


async def _active(session: AsyncSession, user_id: uuid.UUID | None) -> UserRecord | None:
    user = await session.get(UserRecord, user_id) if user_id else None
    return user if user is not None and user.is_active else None


async def owner_for(session: AsyncSession, account: AccountRecord | None, event: EventRecord) -> tuple[UserRecord | None, str | None]:
    """The owner of the matched account (its SDR, else its AE), else the event's owner. Never the rotation."""
    if account is not None:
        for user_id in (account.sdr_id, account.assigned_to_id):
            if person := await _active(session, user_id):
                return person, REASON_ACCOUNT
    if person := await _active(session, event_owner_id(event)):
        return person, REASON_EVENT
    return None, None


async def route(session: AsyncSession, lead: Lead, event: EventRecord, now: datetime, *, by: uuid.UUID | None = None) -> tuple[UserRecord | None, str | None, AccountRecord | None]:
    """Accept the lead as a marketing lead for its owner. No Sales research row, no account, no deal; an open deal is only linked."""
    account = await match_account(session, lead.company_name, lead.domain)
    person, reason = await owner_for(session, account, event)
    if account is not None:
        lead.account_id = account.id
        deal = await open_deal(session, account.id)
        if deal is not None:
            details = await session.get(EventLeadDetailRecord, lead.id)
            if details is not None:
                details.deal_id = deal.id
    if person is None:
        await activity.record(session, lead.id, "assigned", "Event lead: nobody owns the account or the event, so it waits for a person.", agent=AGENT, detail={"assigned": False})
        return None, None, account
    lead.status, lead.assigned_to_id, lead.routing_reason, lead.decided_by_id, lead.decided_at = "marketing_lead", person.id, reason, by, now
    where = f"the owner of {account.name}" if reason == REASON_ACCOUNT and account is not None else "the event's owner"
    await activity.record(session, lead.id, "assigned", f"Event lead accepted as a marketing lead and given to {person.name}, {where} (not the rotation).", agent=AGENT, actor_id=by,
                          detail={"assigned_to": str(person.id), "how": reason, "account_id": str(account.id) if account else None})  # fmt: skip
    return person, reason, account


async def is_event_lead(session: AsyncSession, lead_id: uuid.UUID) -> EventLeadDetailRecord | None:
    return await session.get(EventLeadDetailRecord, lead_id)


async def capture(session: AsyncSession, actor: Actor, event: EventRecord, body: CaptureIn) -> CaptureOut:
    now = datetime.now(UTC)
    channel = f"events:{' '.join(event.name.split())}"
    lead_in = LeadIn(name=body.name, company=body.company, website=body.website, email=body.email, title=body.title, phone=body.phone, message=(body.note or "").strip() or None)
    fields = service.clean(lead_in)
    if isinstance(fields, str):
        raise Unprocessable(fields)
    result = await service.receive(session, [lead_in], form=event.name, channel=channel, imported_by=actor.user_id)
    existing = False
    if result.ids:
        lead = await session.get(Lead, result.ids[0])
    else:  # the same person is already waiting in the inbox: the booth conversation is recorded on that lead
        existing = True
        lead = await session.scalar(select(Lead).where(func.lower(Lead.email) == fields["email"]).order_by(Lead.received_at.desc()).limit(1)) if fields["email"] else None
        if lead is None:
            raise Unprocessable(result.errors[0].message if result.errors else "That lead wasn't saved.")
    details = await session.get(EventLeadDetailRecord, lead.id)
    if details is not None and details.event_id == event.id:
        existing = True
    elif details is None:
        details = EventLeadDetailRecord(lead_id=lead.id, event_id=event.id, rating=body.rating, captured_by_id=actor.user_id, captured_at=now, source=body.source, note=(body.note or None),
                                        day=now.date(), wave=1, workspace=getattr(event, "workspace", None) or "sales")  # fmt: skip
        session.add(details)
        await session.flush()
        await activity.record(session, lead.id, "event_captured", f"Captured at {event.name} by {actor.name}: rated {body.rating}." + (f" Note: {body.note.strip()[:300]}" if body.note and body.note.strip() else ""),
                              actor_id=actor.user_id, detail={"event_id": str(event.id), "rating": body.rating, "source": body.source})  # fmt: skip
    person = reason = account = None
    cfg = await load_settings(session)
    try:
        async with session.begin_nested():
            if cfg.owner_routing_on and lead.status == "pending" and not existing:
                person, reason, account = await route(session, lead, event, now, by=actor.user_id)
            else:
                account = await match_account(session, lead.company_name, lead.domain)
                if account is not None and lead.account_id is None:
                    lead.account_id = account.id
                if account is not None and details is not None and details.deal_id is None:
                    deal = await open_deal(session, account.id)
                    details.deal_id = deal.id if deal else None
            await session.flush()
    except Exception:  # noqa: BLE001  the lead and its sidecar are already saved
        activity_failed = True
    else:
        activity_failed = False
    await session.commit()
    if activity_failed:
        await session.refresh(lead)
    match = await account_match(session, account or (await session.get(AccountRecord, lead.account_id) if lead.account_id else None))
    assignee = person or (await _active(session, lead.assigned_to_id))
    return CaptureOut(lead_id=lead.id, existing=existing, status=lead.status, account=match, assigned_to=assignee.name if assignee else None, routing=reason or lead.routing_reason,
                      deal_linked=bool(details and details.deal_id))  # fmt: skip


async def touch(session: AsyncSession, actor: Actor, event: EventRecord, lead_id: uuid.UUID, body: TouchIn) -> None:
    """A dinner, lunch or coffee invite, logged as a touch on the event lead's own history."""
    details = await is_event_lead(session, lead_id)
    if details is None or details.event_id != event.id:
        raise NotFound("That isn't a lead from this event.")
    await activity.record(session, lead_id, "event_touch", f"{actor.name} invited them to {body.kind}." + (f" {body.note.strip()}" if body.note and body.note.strip() else ""),
                          actor_id=actor.user_id, detail={"event_id": str(event.id), "touch": body.kind})  # fmt: skip
    await session.commit()


def today_window(today: date, start: date | None, end: date | None) -> bool:
    """An event is on today, give or take a day for time zones."""
    if start is None:
        return False
    from datetime import timedelta

    return start - timedelta(days=1) <= today <= (end or start) + timedelta(days=1)


async def settle(session: AsyncSession, lead: Lead, now: datetime, *, by: uuid.UUID | None = None) -> tuple[str, UserRecord | None, AccountRecord | None] | None:
    """The hook for R21's ``automation.settle``: None unless this is an event lead and the owner-routing switch is ON (then the normal rotation is used)."""
    details = await session.get(EventLeadDetailRecord, lead.id)
    if details is None or not (await load_settings(session)).owner_routing_on:
        return None
    event = await session.get(EventRecord, details.event_id)
    if event is None:
        return None
    person, _reason, account = await route(session, lead, event, now, by=by)
    return ("assigned" if person else "nobody"), person, account
