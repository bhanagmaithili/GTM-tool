"""A marketing lead that came for someone already in the CRM: tell the people who own them, and credit marketing's touch (Rakesh, 19 Nov).

"Mark as duplicate and nudge team" in Review does three things and nothing else; nothing is enrolled, paused or sent outside the CRM:
  1. a note on the prospect's timeline, "Came again as a marketing lead from <source> on <date>" (this is also marketing's touch, recorded once per lead);
  2. one TOP-priority My Day task for the account's AE and SDR (both when both exist). On a do-not-contact or held account it goes to the AE/owner and the person who placed
     the hold, and says so. An active sequence is only flagged on the task ("Already in sequence <name>, step N"), never paused;
  3. the task closes by itself when that person does something about the prospect after it was raised: a call, email, LinkedIn message, meeting, WhatsApp, iMessage,
     video pitch or a note logged by them on the prospect (``sweep``, run every minute by the lead automation tick).
No limit per day: each new lead raises its own nudge.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

from sqlalchemy import String, Text, column, func, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.engagement import TOUCHES
from gtm.modules.intake import account_state
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.outreach.system_tasks import tasks

SOURCE = "marketing_lead_nudge"
SYSTEM_KEY = "leadnudge"
COUNTED = (*TOUCHES, "note")  # what a person doing something about the prospect looks like in activities
_activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("contact_id", UUID(as_uuid=True)), column("type", String), column("source", String), column("content", Text),
    column("created_at"), column("created_by_id", UUID(as_uuid=True)), column("metadata", JSONB),
)  # fmt: skip


def _recipients(state: account_state.State) -> list[tuple[uuid.UUID, str]]:
    """Who to tell, with why: the AE and SDR; on a do-not-contact or held account the owner and whoever placed the hold."""
    if state.dnd or state.prospect_dnd or state.on_hold:
        wanted = [(state.owner_id, "the account's owner"), (state.hold_by_id, "who put it on hold")]
    else:
        wanted = [(state.owner_id, "the account's AE"), (state.sdr_id, "the account's SDR")]
    seen: dict[uuid.UUID, str] = {}
    for person, why in wanted:
        if person is not None and person not in seen:
            seen[person] = why
    return list(seen.items())


def _source(lead: Lead) -> str:
    return (lead.form or lead.channel or "a form").strip()


async def came_again(session: AsyncSession, lead: Lead, by: uuid.UUID | None, now: datetime) -> dict[str, object]:
    """Record the touch and raise the nudges for a lead that matches a person or account we already have. Returns what was done, for the lead's history."""
    state = await account_state.of_lead(session, lead)
    who = state.prospect_name or " ".join(filter(None, [lead.first_name, lead.last_name])) or lead.email or "A lead"
    where = state.account_name or lead.company_name or lead.domain or "an existing account"
    when, source = f"{now:%d %b %Y}", _source(lead)
    noted = False
    if state.prospect_id is not None and not lead.is_test:
        marker = {"lead_id": str(lead.id), "source": source}
        if not await session.scalar(select(_activities.c.id).where(_activities.c.contact_id == state.prospect_id, _activities.c.source == "marketing_lead", _activities.c.metadata["lead_id"].astext == str(lead.id)).limit(1)):
            await session.execute(_activities.insert().values(
                id=uuid.uuid4(), contact_id=state.prospect_id, type="note", source="marketing_lead", content=f"Came again as a marketing lead from {source} on {when}." + (f" It said: “{lead.message}”" if lead.message else ""),
                created_at=now, created_by_id=by, metadata=marker,
            ))  # fmt: skip
            noted = True
    raised = 0
    if not lead.is_test:  # a test lead never nudges anyone
        flag = f" Already in sequence {state.campaign}, step {state.campaign_step}." if state.campaign else ""
        hold = " The account is on do-not-contact or on hold: nothing starts by itself, and it is yours to decide." if state.dnd or state.prospect_dnd or state.on_hold else ""
        for person, why in _recipients(state):
            key = f"{SYSTEM_KEY}:{lead.id}:{person}"
            if await session.scalar(select(tasks.c.id).where(tasks.c.system_key == key).limit(1)):
                continue
            await session.execute(tasks.insert().values(
                id=uuid.uuid4(), entity_type="contact" if state.prospect_id else "company", entity_id=state.prospect_id or state.account_id, task_type="manual",
                title=f"New marketing lead: {who} from {where} also came in as a marketing lead"[:500],
                description=f"You are told because you are {why}. They came from {source}" + (f" and said: “{lead.message}”" if lead.message else "") + f".{flag}{hold}",
                status="open", priority="high", source=SOURCE, recommended_action=None, action_payload={"lead_id": str(lead.id), "prospect_id": str(state.prospect_id) if state.prospect_id else None, "account_id": str(state.account_id) if state.account_id else None},
                system_key=key, due_at=now, created_by_id=by, assigned_to_id=person, created_at=now, updated_at=now, workspace="sales",
            ))  # fmt: skip
            raised += 1
    return {"noted": noted, "nudged": raised, "recipients": [str(p) for p, _ in _recipients(state)]}


async def sweep(session: AsyncSession, now: datetime) -> int:
    """Close each open nudge whose person has since logged a call, email, LinkedIn touch, meeting or note on the prospect (or, with no prospect, anyone at the account)."""
    open_ = (await session.execute(select(tasks.c.id, tasks.c.entity_type, tasks.c.entity_id, tasks.c.assigned_to_id, tasks.c.created_at, tasks.c.action_payload).where(tasks.c.source == SOURCE, tasks.c.status == "open"))).all()
    closed = 0
    for row in open_:
        payload = row.action_payload if isinstance(row.action_payload, dict) else json.loads(row.action_payload or "{}")
        contact = payload.get("prospect_id")
        if not contact or row.assigned_to_id is None:
            continue
        acted = await session.scalar(select(_activities.c.id).where(
            _activities.c.contact_id == uuid.UUID(contact), _activities.c.created_by_id == row.assigned_to_id, _activities.c.type.in_(COUNTED), _activities.c.created_at >= row.created_at,
            func.coalesce(_activities.c.source, "") != "marketing_lead",
        ).limit(1))  # fmt: skip
        if acted is not None:
            await session.execute(update(tasks).where(tasks.c.id == row.id, tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now))
            closed += 1
    return closed


async def open_for(session: AsyncSession, user_id: uuid.UUID) -> list[dict[str, object]]:
    """This person's open nudges, newest first, for the top alerts on Review & send (My Day shows the same rows as top-priority tasks)."""
    rows = (await session.execute(select(tasks.c.id, tasks.c.title, tasks.c.description, tasks.c.created_at, tasks.c.action_payload).where(tasks.c.source == SOURCE, tasks.c.status == "open", tasks.c.assigned_to_id == user_id).order_by(tasks.c.created_at.desc()).limit(50))).all()
    out: list[dict[str, object]] = []
    for row in rows:
        payload = row.action_payload if isinstance(row.action_payload, dict) else json.loads(row.action_payload or "{}")
        email = None
        if payload.get("lead_id"):
            email = await session.scalar(select(Lead.email).where(Lead.id == uuid.UUID(payload["lead_id"])))
        out.append({"id": row.id, "title": row.title, "description": row.description, "created_at": row.created_at, "prospect_id": payload.get("prospect_id"), "account_id": payload.get("account_id"), "lead_email": email})
    return out
