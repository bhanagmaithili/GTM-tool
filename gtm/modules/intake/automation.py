"""Lead automation (R21 release 3, 14 Nov 2026): the switches, the SDR hand-out and the tick that moves a lead along.

Every switch ships OFF. With them on, a lead is qualified as it arrives (intake/qualify_leads.py), a fit one is accepted and given an SDR by territory
(intake/territory.py, the routing rotation), a non-fit one is marked Not a fit with the reason, and nobody is lost: a lead stays pending, and
visible in the inbox, whenever an agent is slow, down or has no answer. Only leads that arrived after the qualify switch went on are touched.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intake import activity, routing, side, territory
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.intake.models import LeadAutomationRecord, LeadSequenceRuleRecord
from gtm.modules.intake.schemas import AutomationChange, SequenceRules
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord

LOCATION_WAIT = timedelta(minutes=30)  # a location lookup that hasn't answered by then no longer holds the lead
BATCH = 50
AGENT = "Lead automation"


async def load(session: AsyncSession) -> LeadAutomationRecord:
    row = await session.get(LeadAutomationRecord, 1)
    if row is None:
        row = LeadAutomationRecord(id=1, qualify_on=False, location_on=False, auto_accept_on=False, chat_post_on=False, partner_route_on=False, partner_alert_on=False, exa_daily_cap=100, exa_alert_at=80)
        session.add(row)
        await session.flush()
    return row


async def save(session: AsyncSession, actor: Actor, change: AutomationChange) -> LeadAutomationRecord:
    row = await load(session)
    values = change.model_dump(exclude_none=True)
    if values.get("exa_alert_at", row.exa_alert_at) > values.get("exa_daily_cap", row.exa_daily_cap):
        raise Unprocessable("The Exa alert level can't be above the daily cap.")
    if values.get("qualify_on") and not row.qualify_on:
        row.active_since = datetime.now(UTC)  # leads already waiting are never swept in
    for name, value in values.items():
        setattr(row, name, value)
    row.updated_by_id, row.updated_at = actor.user_id, datetime.now(UTC)
    await session.commit()
    return row


async def events_of(session: AsyncSession, lead_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Event]]:
    out: dict[uuid.UUID, list[Event]] = {one: [] for one in lead_ids}
    if lead_ids:
        for row in (await session.scalars(select(Event).where(Event.lead_id.in_(lead_ids)).order_by(Event.at, Event.id))).all():
            out[row.lead_id].append(row)
    return out


def _last(events: list[Event], *kinds: str) -> Event | None:
    return next((event for event in reversed(events) if event.kind in kinds), None)


async def _slot_ready(session: AsyncSession, key: str) -> bool:
    from gtm.modules.sourcing.models import StudioJobSlotRecord

    slot = await session.get(StudioJobSlotRecord, key)
    return slot is not None and slot.ready


async def settle(session: AsyncSession, lead: Lead, events: list[Event], cfg: LeadAutomationRecord, now: datetime, *, by: uuid.UUID | None = None) -> str:
    """Give a fit lead its SDR. Returns "waiting" (a location lookup is out), "assigned", or "nobody" (no one in that rotation: it waits for a person)."""
    from gtm.modules.events import during_capture
    from gtm.modules.intake import follow_up, location

    if lead.side == "partnership":
        return await side.route_partner(session, lead, cfg, now, by=by)  # the Sales territories and rotation never see a partnership lead
    event_route = await during_capture.settle(session, lead, now, by=by)  # an event lead goes to its account's owner or the event's owner, never the rotation (switch OFF by default)
    if event_route is not None:
        result, person, account = event_route
        if person is not None:
            if account is None:
                await _follow_up(session, lead, person, cfg, now)  # a new company is researched as before; a company we already have is not
            else:
                await follow_up.chat_post(session, lead, person, cfg, now)
        return result
    held = await _guard(session, lead, now)  # a lead on an account that is do-not-contact, on hold, has a live deal, an owner or is in outreach waits for a person (Rakesh, 19 Nov)
    if held:
        return "held"
    row, settings = await routing.load(session)
    found = territory.from_form(lead.country, lead.raw, settings.us_countries)
    if found is None:
        looked = _last(events, "location_found")
        if looked is not None and territory.from_code((looked.detail or {}).get("country_code")):
            code = (looked.detail or {}).get("country_code")
            found = (territory.from_code(code) or "outside_us", f"a lookup of the person's location ({(looked.detail or {}).get('source') or 'MoltSets'}) found {code}")
    if found is None and cfg.location_on and await _slot_ready(session, location.SLOT) and _last(events, "location_none") is None:
        sent = _last(events, "location_sent")
        if sent is None or (now.replace(tzinfo=UTC) - sent.at.astimezone(UTC)) < LOCATION_WAIT and _last(events, "location_found") is None:
            return "waiting"
    if found is None:
        account = await session.scalar(select(AccountRecord).where(AccountRecord.domain == lead.domain, AccountRecord.deleted_at.is_(None), AccountRecord.merged_into_id.is_(None)).limit(1)) if lead.domain else None
        where = territory.from_account(account.region, settings.us_countries) if account is not None and account.region else None
        found = (where, f"the account {account.name} is in {account.region}") if where and account is not None else None
    if found is None:
        found = (territory.from_arrival(lead.received_at), f"nothing else said, so by the time it arrived ({lead.received_at.astimezone(UTC):%H:%M} UTC)")
    where, how = found
    turn = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({m.user_id for m in routing.pool(settings, where)})))).all()} if routing.pool(settings, where) else {}
    member = routing.next_member(settings, row.last_pick if row else {}, where, {i for i, u in turn.items() if u.is_active})
    label = "in the US" if where == "us" else "outside the US"
    if member is None:
        activity.add(session, lead.id, "assigned", f"Nobody is in the rotation for people {label} ({how}): it waits for a person.", agent=AGENT, detail={"territory": where, "assigned": False})
        return "nobody"
    person = turn[member.user_id]
    lead.status, lead.assigned_to_id, lead.routing_reason, lead.decided_by_id, lead.decided_at = "marketing_lead", person.id, "rotation", by, now
    await routing.record_pick(session, person.id, where)
    activity.add(session, lead.id, "assigned", f"Accepted as a marketing lead and given to {person.name}: {how}, so the rotation for people {label}.", agent=AGENT, actor_id=by, detail={"territory": where, "how": how, "assigned_to": str(person.id)})
    await _follow_up(session, lead, person, cfg, now)
    from gtm.modules.intake import first_touch

    await first_touch.apply(session, lead, agent=AGENT)  # campaign, asset and UTMs onto the account and prospect it now has; never over a first touch
    return "assigned"


async def _guard(session: AsyncSession, lead: Lead, now: datetime) -> bool:
    """True when the lead's matched account says it must not be accepted by itself; the lead stays pending with the reason in its history, once."""
    from gtm.modules.intake import account_state

    try:
        async with session.begin_nested():
            blocker = (await account_state.of_lead(session, lead)).blocker()
    except Exception:  # noqa: BLE001  a lookup that fails must never block routing of a clean lead, nor accept a doubtful one: it waits
        said = await session.scalar(select(Event.id).where(Event.lead_id == lead.id, Event.kind == "assigned", Event.detail["held"].astext == "unchecked").limit(1))
        if said is None:  # once per lead, not on every minute pass
            activity.add(session, lead.id, "assigned", "The account could not be checked, so the lead waits for a person instead of being accepted by itself.", agent=AGENT, detail={"assigned": False, "held": "unchecked"})
        return True
    if blocker is None:
        return False
    code, words = blocker
    already = await session.scalar(select(Event.id).where(Event.lead_id == lead.id, Event.kind == "assigned", Event.detail["held"].astext == code).limit(1))
    if already is None:
        activity.add(session, lead.id, "assigned", f"Not accepted by itself: {words} It waits in the inbox for a person to review.", agent=AGENT, detail={"assigned": False, "held": code})
    return True


async def _follow_up(session: AsyncSession, lead: Lead, person: UserRecord, cfg: LeadAutomationRecord, now: datetime) -> None:
    """The company enters Sales sourcing tagged marketing; the chat post goes out when it is on. Neither can undo the assignment."""
    from gtm.modules.intake import follow_up

    steps = [lambda: follow_up.add_to_research(session, lead, now), lambda: follow_up.chat_post(session, lead, person, cfg, now)]
    for step in steps:
        try:
            async with session.begin_nested():
                await step()
        except Exception as error:  # noqa: BLE001
            activity.add(session, lead.id, "research_started", f"A follow-up step failed and was skipped: {str(error)[:200]}", agent=AGENT)
    if cfg.sequence_on:  # its own guards and history lines: whatever happens, the assignment above stands
        from gtm.modules.intake import sequence_start

        await sequence_start.start(session, lead, person, cfg, now)


async def advance(session: AsyncSession, now: datetime, cfg: LeadAutomationRecord) -> int:
    """Fit leads still waiting for an SDR get one (or keep waiting for the location lookup)."""
    fit = select(Event.lead_id).where(Event.kind == "fit")
    done = select(Event.lead_id).where(Event.kind == "assigned")
    leads = (await session.scalars(
        select(Lead).where(Lead.status == "pending", Lead.id.in_(fit), Lead.id.not_in(done), Lead.received_at >= (cfg.active_since or datetime.now(UTC))).order_by(Lead.received_at).limit(BATCH).with_for_update(skip_locked=True)
    )).all()  # fmt: skip
    events = await events_of(session, [lead.id for lead in leads])
    moved = 0
    for lead in leads:
        if await settle(session, lead, events[lead.id], cfg, now) != "waiting":
            moved += 1
    await session.commit()
    return moved


async def tick(session: AsyncSession, now: datetime, *, allowed: bool = True) -> int:
    """One pass of the sourcing tick: send new leads to the agents, take fit ones on. Does nothing while every switch is off."""
    from gtm.modules.intake import location, qualify_leads

    from gtm.modules.intake import unassigned_notice

    cfg = await load(session)
    if allowed:  # the daily "no SDR yet" notice to approvers: its own switch (off), never raises
        await unassigned_notice.notify(session, now, cfg)
        await session.commit()
        from gtm.modules.intake import nudge

        try:  # a nudge closes itself once its person has acted on the prospect; never raises into the tick
            await nudge.sweep(session, now)
            await session.commit()
        except Exception:  # noqa: BLE001
            await session.rollback()
    if not allowed:
        return 0
    sent = 0
    if cfg.qualify_on or cfg.auto_accept_on:
        sent = await qualify_leads.plan(session, now, cfg) if cfg.qualify_on else 0
        if cfg.auto_accept_on:
            sent += await location.plan(session, now, cfg)
            sent += await advance(session, now, cfg)
    if cfg.partner_alert_on:
        sent += await side.late_alert(session, now, cfg)  # its own switch; nothing posts until the Partnership leads space is set
    return sent


async def overturn(session: AsyncSession, actor: Actor, lead_id: uuid.UUID, now: datetime) -> str:
    """An approver overturns a Not a fit: it follows the fit path in full, and the history says who did it."""
    lead = await session.get(Lead, lead_id, with_for_update=True)
    if lead is None:
        raise NotFound("That lead isn't in the inbox.")
    if lead.status != "not_a_fit":
        raise Unprocessable("Only a lead marked Not a fit can be overturned.")
    cfg = await load(session)
    lead.status, lead.reason, lead.decided_by_id, lead.decided_at = "pending", None, None, None
    activity.add(session, lead.id, "annie_overturned", f"Overturned by {actor.name}: it follows the fit path.", actor_id=actor.user_id)
    activity.add(session, lead.id, "fit", f"Fit, by {actor.name}'s decision.", actor_id=actor.user_id)
    result = "pending"
    if cfg.auto_accept_on:
        result = await settle(session, lead, await _events(session, lead.id), cfg, now, by=actor.user_id)
    await session.commit()
    return result


async def _events(session: AsyncSession, lead_id: uuid.UUID) -> list[Event]:
    return (await events_of(session, [lead_id]))[lead_id]


def view(row: LeadAutomationRecord, **extra: Any) -> dict[str, Any]:
    return {"qualify_on": row.qualify_on, "location_on": row.location_on, "auto_accept_on": row.auto_accept_on, "chat_post_on": row.chat_post_on, "partner_route_on": row.partner_route_on, "partner_alert_on": row.partner_alert_on, "website_webhook_on": bool(row.website_webhook_on), "arrival_alert_on": bool(row.arrival_alert_on), "linkedin_relay_on": bool(row.linkedin_relay_on), "linkedin_pull_on": bool(row.linkedin_pull_on), "sequence_on": bool(row.sequence_on), "unassigned_notice_on": bool(row.unassigned_notice_on), "exa_daily_cap": row.exa_daily_cap, "exa_alert_at": row.exa_alert_at, **extra}


async def sequence_rules(session: AsyncSession) -> list[LeadSequenceRuleRecord]:
    return list((await session.scalars(select(LeadSequenceRuleRecord).order_by(LeadSequenceRuleRecord.position, LeadSequenceRuleRecord.created_at))).all())


async def save_sequence_rules(session: AsyncSession, actor: Actor, body: SequenceRules) -> list[LeadSequenceRuleRecord]:
    """Replace the list, in the order given. A target must be a Review and send sequence that is not archived; a draft one may be saved but nobody is enrolled until it is published."""
    from gtm.modules.sequences.models import SequenceRecord

    for index, one in enumerate(body.rules, 1):
        target = await session.get(SequenceRecord, one.sequence_id)
        if target is None or target.archived_at is not None:
            raise Unprocessable(f"Rule {index}: that sequence doesn't exist.")
        if not target.reviewed:
            raise Unprocessable(f"Rule {index}: {target.name} sends on its own. Pick a Review and send sequence.")
    await session.execute(delete(LeadSequenceRuleRecord))
    rows = [LeadSequenceRuleRecord(id=uuid.uuid4(), position=index, created_by_id=actor.user_id, **one.model_dump(exclude={"id"})) for index, one in enumerate(body.rules)]
    session.add_all(rows)
    await session.commit()
    return rows
