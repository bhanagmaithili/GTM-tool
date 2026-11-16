"""The event's leads, the end-of-day debrief and the expected-guest list (Events P5)."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events import during_capture as capture
from gtm.modules.events import during_ended as ended
from gtm.modules.events.during_models import EventDebriefSuggestionRecord, EventGuestRecord, EventLeadDetailRecord
from gtm.modules.events.during_schemas import DebriefView, EventLead, Guest, GuestEdit, GuestIn, LeadEdit
from gtm.modules.events.models import EventRecord
from gtm.modules.intake import activity
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord


async def _names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    return {r.id: r.name for r in await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))} if ids else {}


async def leads_of(session: AsyncSession, event: EventRecord, day: date | None = None, *, show: str = "open") -> list[EventLead]:
    """``show``: open (no end status: the working views), ended (only ended leads) or all."""
    d = EventLeadDetailRecord
    statement = select(d, Lead).join(Lead, Lead.id == d.lead_id).where(d.event_id == event.id)
    if show == "open":
        statement = statement.where(d.end_status.is_(None))
    elif show == "ended":
        statement = statement.where(d.end_status.is_not(None))
    if day is not None:
        statement = statement.where(d.day == day)
    rows = (await session.execute(statement.order_by(d.captured_at))).all()
    suggestions = {s.lead_id: s for s in (await session.scalars(select(EventDebriefSuggestionRecord).where(
        EventDebriefSuggestionRecord.event_id == event.id, EventDebriefSuggestionRecord.status == "proposed").order_by(EventDebriefSuggestionRecord.created_at))).all()}  # fmt: skip
    people = await _names(session, {r[1].assigned_to_id for r in rows} | {r[0].captured_by_id for r in rows})
    accounts = {a.id: a for a in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_({r[1].account_id for r in rows if r[1].account_id})))).all()} if any(r[1].account_id for r in rows) else {}
    out = []
    for row in rows:
        det, lead = row[0], row[1]
        sug = suggestions.get(lead.id)
        out.append(EventLead(
            lead_id=lead.id, name=" ".join(filter(None, [lead.first_name, lead.last_name])) or (lead.email or "Unknown"), company=lead.company_name or lead.domain, title=lead.title, email=lead.email,
            status=lead.status, rating=det.rating, note=det.note, next_step=det.next_step, next_step_due=det.next_step_due, outcome=det.outcome, attended=det.attended, source=det.source,
            captured_at=det.captured_at, captured_by=people.get(det.captured_by_id), assigned_to=people.get(lead.assigned_to_id),
            account=await capture.account_match(session, accounts.get(lead.account_id)) if lead.account_id else None,
            suggestion=sug.proposed if sug else None, suggestion_id=sug.id if sug else None,
            end_status=det.end_status, end_status_at=det.end_status_at, deal_id=det.deal_id, convert_blocked=ended.blocked_reason(lead, accounts.get(lead.account_id), det),
        ))  # fmt: skip
    return out


async def debrief(session: AsyncSession, event: EventRecord, day: date | None, agent_ready: bool) -> DebriefView:
    leads = await leads_of(session, event, day)
    counts = {"total": len(leads), **{k: sum(1 for x in leads if x.rating == k) for k in ("hot", "warm", "cold")}, "untouched": sum(1 for x in leads if not x.next_step and not x.outcome)}
    return DebriefView(event_id=event.id, leads=leads, counts=counts, agent_ready=agent_ready)


async def _change(session: AsyncSession, actor: Actor, event: EventRecord, lead_id: uuid.UUID, changes: dict) -> list[str]:
    det = await session.get(EventLeadDetailRecord, lead_id)
    lead = await session.get(Lead, lead_id, with_for_update=True)
    if det is None or lead is None or det.event_id != event.id:
        raise NotFound("That isn't a lead from this event.")
    said: list[str] = []
    for key in ("rating", "outcome", "next_step", "next_step_due", "attended"):
        if key in changes and getattr(det, key) != changes[key]:
            said.append(f"{key.replace('_', ' ')}: {getattr(det, key) or 'none'} to {changes[key] or 'none'}")
            setattr(det, key, changes[key])
    status = changes.get("status")
    if status and status != lead.status:
        if status == "marketing_lead":
            person, reason, _ = await capture.route(session, lead, event, datetime.now(UTC), by=actor.user_id)
            if person is None:
                raise Unprocessable("Nobody owns the account or the event, so there is no one to give this lead to. Set the event's owner first.")
        else:
            lead.status = status
            lead.decided_by_id, lead.decided_at = (None, None) if status == "pending" else (actor.user_id, datetime.now(UTC))
            if status == "pending":
                lead.assigned_to_id = lead.routing_reason = None
        said.append(f"status: {status.replace('_', ' ')}")
    if said:
        await activity.record(session, lead_id, "event_debrief", f"Debrief by {actor.name}: " + "; ".join(said), actor_id=actor.user_id, detail={"event_id": str(event.id), "changes": [str(s) for s in said]})
    return said


async def edit_lead(session: AsyncSession, actor: Actor, event: EventRecord, lead_id: uuid.UUID, body: LeadEdit) -> None:
    await _change(session, actor, event, lead_id, body.model_dump(exclude_unset=True))
    await session.commit()


async def decide_suggestion(session: AsyncSession, actor: Actor, event: EventRecord, suggestion_id: uuid.UUID, *, apply: bool) -> None:
    """A person applies (or dismisses) what the agent proposed. Applying changes only the fields the agent gave."""
    row = await session.get(EventDebriefSuggestionRecord, suggestion_id)
    if row is None or row.event_id != event.id:
        raise NotFound("That suggestion doesn't exist.")
    if row.status != "proposed":
        raise Unprocessable("That suggestion has already been decided.")
    if apply:
        p = row.proposed or {}
        changes = {k: p[k] for k in ("rating", "next_step") if p.get(k)}
        if p.get("status") in ("demo_scheduled", "cold", "no_show"):
            changes["outcome"] = p["status"]
        await _change(session, actor, event, row.lead_id, changes)
    row.status, row.decided_by_id, row.decided_at = "applied" if apply else "dismissed", actor.user_id, datetime.now(UTC)
    await session.commit()


# ---- expected guests --------------------------------------------------------------------------------------------------------------------------------

async def guests_of(session: AsyncSession, event: EventRecord, day: date | None = None) -> list[Guest]:
    g = EventGuestRecord
    statement = select(g).where(g.event_id == event.id)
    if day is not None:
        from datetime import datetime as dt, time, timedelta

        start = dt.combine(day - timedelta(days=1), time.min, tzinfo=UTC)
        end = dt.combine(day + timedelta(days=2), time.min, tzinfo=UTC)
        statement = statement.where((g.time.is_(None)) | ((g.time >= start) & (g.time < end)))
    rows = (await session.scalars(statement.order_by(g.time.is_(None), g.time, g.created_at))).all()
    people = await _names(session, {r.host_user_id for r in rows})
    accounts = {a.id: a.name for a in (await session.execute(select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_({r.account_id for r in rows if r.account_id}))))} if any(r.account_id for r in rows) else {}
    return [Guest(id=r.id, person=r.person, account_id=r.account_id, account_name=accounts.get(r.account_id), host=people.get(r.host_user_id), host_user_id=r.host_user_id, time=r.time, gift=r.gift,
                  gift_given=r.gift_given, attended=r.attended, lead_id=r.lead_id, note=r.note) for r in rows]  # fmt: skip


async def add_guest(session: AsyncSession, event: EventRecord, body: GuestIn) -> uuid.UUID:
    row = EventGuestRecord(id=uuid.uuid4(), event_id=event.id, workspace=getattr(event, "workspace", None) or "sales", day=body.time.date() if body.time else None,
                           **body.model_dump(exclude={"time"}), time=body.time)  # fmt: skip
    session.add(row)
    await session.commit()
    return row.id


async def edit_guest(session: AsyncSession, event: EventRecord, guest_id: uuid.UUID, body: GuestEdit) -> None:
    row = await session.get(EventGuestRecord, guest_id)
    if row is None or row.event_id != event.id:
        raise NotFound("That guest isn't on this event's list.")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("lead_id"):
        det = await session.get(EventLeadDetailRecord, changes["lead_id"])
        if det is None or det.event_id != event.id:
            raise Unprocessable("That lead isn't from this event.")
        changes.setdefault("attended", True)
    for key, value in changes.items():
        setattr(row, key, value)
    if "time" in changes:
        row.day = row.time.date() if row.time else None
    await session.commit()
