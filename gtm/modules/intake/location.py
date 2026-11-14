"""The lead location lookup (R21 release 3): where is a lead's person, when the form didn't say.

A Studio job (slot ``marketing.location``, seeded OFF) takes {lead_id, name, company, domain, title, linkedin_url, email, country} for up to 20 leads and
answers {lead_id, location, country_code, source: moltsets|exa, confidence}. MoltSets first (no Apollo ever); Exa only as the fallback, and only while
today's Exa lookups are under the daily cap (default 100): the payload says ``allow_exa``. The admin is told when the day's count reaches the alert level (80).
An answer, or none, goes into the lead's history; the lead never waits more than 30 minutes for it (intake/automation.py).
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.intake import activity, automation, territory
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.intake.models import LeadAutomationRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord

SLOT = "marketing.location"
RUN_TYPE = "lead_location"
BATCH = 20
AGENT = "Location lookup"


async def exa_today(session: AsyncSession, now: datetime) -> int:
    day = now.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=UTC)
    return await session.scalar(select(func.count()).select_from(Event).where(Event.kind == "location_found", Event.at >= day, Event.detail["source"].astext == "exa")) or 0


async def plan(session: AsyncSession, now: datetime, cfg: LeadAutomationRecord) -> int:
    """One run for the fit leads whose form gave no country and whose lookup hasn't been sent. Needs the location switch and the slot on."""
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if not cfg.location_on or slot is None or not slot.ready or cfg.active_since is None:
        return 0
    fit = select(Event.lead_id).where(Event.kind == "fit")
    closed = select(Event.lead_id).where(Event.kind.in_(("assigned", "location_sent", "location_found", "location_none")))
    leads = (await session.scalars(
        select(Lead).where(Lead.status == "pending", Lead.id.in_(fit), Lead.id.not_in(closed), Lead.received_at >= cfg.active_since).order_by(Lead.received_at).limit(BATCH).with_for_update(skip_locked=True)
    )).all()  # fmt: skip
    _, settings = await territory_settings(session)
    send = [lead for lead in leads if territory.from_form(lead.country, lead.raw, settings.us_countries) is None]
    if not send:
        return 0
    session.add(StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, queued_at=now, counts={"leads": len(send)}, skipped=[],
        request={"run_type": RUN_TYPE, "lead_ids": [str(lead.id) for lead in send]},
    ))  # fmt: skip
    for lead in send:
        activity.add(session, lead.id, "location_sent", "Asked the location lookup where this person is (MoltSets first, Exa as the fallback).", agent=AGENT, at=now.replace(tzinfo=UTC))
    await session.commit()
    return len(send)


async def territory_settings(session: AsyncSession) -> tuple[Any, Any]:
    from gtm.modules.intake import routing

    return await routing.load(session)


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    ids = [uuid.UUID(str(value)) for value in (run.request or {}).get("lead_ids") or []]
    leads = (await session.scalars(select(Lead).where(Lead.id.in_(ids)))).all() if ids else []
    if not leads:
        raise StudioError("Those leads have gone since this was queued.")
    cfg = await automation.load(session)
    items = [
        {"lead_id": str(lead.id), "first_name": lead.first_name, "last_name": lead.last_name, "company_name": lead.company_name, "domain": lead.domain, "title": lead.title, "email": lead.email,
         "linkedin_url": (lead.raw or {}).get("linkedin_url") or (lead.raw or {}).get("linkedin"), "country": lead.country}
        for lead in leads
    ]  # fmt: skip
    return {"run_type": RUN_TYPE, "leads": items, "allow_exa": await exa_today(session, now) < cfg.exa_daily_cap}


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    run.status, run.ended_at, run.error = status, now, error
    answers = {str(item.get("lead_id")): item for item in ((output or {}).get("leads") or (output or {}).get("results") or []) if isinstance(item, dict)}
    ids = [uuid.UUID(str(value)) for value in (run.request or {}).get("lead_ids") or []]
    cfg = await automation.load(session)
    for lead in (await session.scalars(select(Lead).where(Lead.id.in_(ids)))).all() if ids else []:
        item = answers.get(str(lead.id)) or {}
        code = str(item.get("country_code") or "").strip().upper()[:2] or None
        if status == "succeeded" and code:
            source = "exa" if str(item.get("source") or "").lower() == "exa" else "moltsets"
            place = str(item.get("location") or "").strip() or code
            activity.add(session, lead.id, "location_found", f"Found where the person is: {place} ({code}), by {source}.", agent=AGENT, detail={"country_code": code, "location": place, "source": source, "confidence": item.get("confidence")})
        else:
            activity.add(session, lead.id, "location_none", "The location lookup found nothing; it goes by the account's country, else the time it arrived.", agent=AGENT)
    run.ingested_at = now
    used = await exa_today(session, now)
    if used >= cfg.exa_alert_at:
        from gtm.modules.notifications import events as notification_events
        from gtm.modules.enrichment import providers

        problem = f"The lead location lookup has used Exa {used} times today (alert at {cfg.exa_alert_at}, daily cap {cfg.exa_daily_cap}). Past the cap it uses MoltSets only."
        await notification_events.provider_problem(session, "exa", problem, run.id, f"provider:exa:leadlocation:{now:%Y-%m-%d}", (await providers.load_settings(session)).alert_emails, now)
