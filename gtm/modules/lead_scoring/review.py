"""Not a fit, to review: the leads the rules or the AI marked Not a fit that no person has yet confirmed or overturned (oldest first). A person confirms it (final) or overturns it with a reason (the lead goes back to the status it would have had, through the same overturn the lead inbox already has).

Nothing is sent from here. A lead a person decided is never touched by the engine again: a confirmed one stays out of routing, an overturned one is no longer Not a fit.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake import activity, automation
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.lead_scoring import service
from gtm.modules.lead_scoring.models import LeadScoreRecord as Score
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable


def _marked(events: list[Event]) -> Event | None:
    return next((e for e in sorted(events, key=lambda e: e.at, reverse=True) if e.kind == "not_a_fit"), None)


def _confirmed(events: list[Event], marked: Event | None) -> Event | None:
    return next((e for e in events if e.kind == "not_a_fit_confirmed" and marked is not None and e.at >= marked.at), None)


def _by(marked: Event) -> str:
    return "A person" if marked.actor_id else "AI" if marked.agent else "Rule"


async def waiting(session: AsyncSession) -> list[dict[str, Any]]:
    """Every real lead marked Not a fit and not yet decided by a person, oldest mark first, with the reason and the scores behind it."""
    leads = list((await session.scalars(select(Lead).where(Lead.status == "not_a_fit", Lead.is_test.is_(False)))).all())
    if not leads:
        return []
    by_lead: dict[uuid.UUID, list[Event]] = {}
    for e in (await session.scalars(select(Event).where(Event.lead_id.in_([l.id for l in leads])))).all():
        by_lead.setdefault(e.lead_id, []).append(e)
    scores = {s.lead_id: s for s in (await session.scalars(select(Score).where(Score.lead_id.in_([l.id for l in leads])))).all()}
    out = []
    for lead in leads:
        events = by_lead.get(lead.id, [])
        marked = _marked(events)
        if marked is None or _confirmed(events, marked) is not None:
            continue
        score = scores.get(lead.id)
        out.append({"lead_id": lead.id, "name": " ".join(x for x in (lead.first_name, lead.last_name) if x) or lead.email or "Unknown", "company": lead.company_name, "title": lead.title, "source": lead.form or lead.channel,
                    "marked_by": _by(marked), "reason": marked.summary, "marked_at": marked.at, "profile": score.profile if score else None, "activity": score.activity if score else 0})  # fmt: skip
    return sorted(out, key=lambda r: r["marked_at"])


async def confirm(session: AsyncSession, actor: Actor, lead_id: uuid.UUID, now: datetime) -> None:
    lead = await session.get(Lead, lead_id, with_for_update=True)
    if lead is None:
        raise NotFound("That lead doesn't exist.")
    if lead.status != "not_a_fit":
        raise Unprocessable("Only a lead marked Not a fit can be confirmed.")
    events = list((await session.scalars(select(Event).where(Event.lead_id == lead_id))).all())
    if _confirmed(events, _marked(events)) is not None:
        raise Conflict("This Not a fit was already confirmed.")
    activity.add(session, lead_id, "not_a_fit_confirmed", f"Not a fit confirmed by {actor.name}.", actor_id=actor.user_id, at=now.replace(tzinfo=None) if now.tzinfo else now)
    await service.score_lead(session, lead, now)


async def overturn(session: AsyncSession, actor: Actor, lead_id: uuid.UUID, reason: str, now: datetime) -> str:
    """Overturn needs a reason. The lead then follows the fit path in full (the lead inbox's own overturn), and the reason is kept in its history."""
    text = " ".join((reason or "").split())
    if not text:
        raise Unprocessable("Say why: overturning a Not a fit needs a reason.")
    result = await automation.overturn(session, actor, lead_id, now)  # raises for a lead that is not marked Not a fit; commits
    activity.add(session, lead_id, "annie_overturned", f"Reason for overturning, by {actor.name}: {text[:1000]}", actor_id=actor.user_id)
    lead = await session.get(Lead, lead_id)
    if lead is not None:
        await service.score_lead(session, lead, now)
    await session.flush()
    return result
