"""Test helpers: the two things an event needs before it can be Qualified: a fit summary and the CEO's recorded decision (a qualification approval answered Go)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select

from gtm.modules.events import approvals
from gtm.modules.events.fit_research_models import EventFitResearchRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.platform.auth import Actor, capabilities_for
from gtm.platform.identity import UserRecord
from tests.gtm.factories import make_user

NOW = datetime(2026, 11, 2, 9, 0)


async def ceo_actor(session) -> Actor:
    """The CEO (the only role that records the decision); one is made when there is none."""
    ceo = await session.scalar(select(UserRecord.id).where(UserRecord.role == "ceo").limit(1))
    if ceo is None:
        ceo = await make_user(session, role="ceo")
    return Actor(
        user_id=ceo,
        email="ceo@beacon.test",
        name="CEO",
        role="ceo",
        capabilities=await capabilities_for(session, "ceo", ceo),
    )


async def grant_fit(session, event) -> None:
    """A usable fit summary for the event (a fit research row that names a company)."""
    if await session.scalar(select(EventFitResearchRecord.id).where(EventFitResearchRecord.event_id == event.id).limit(1)) is None:
        session.add(EventFitResearchRecord(id=uuid.uuid4(), event_id=event.id, workspace=event.workspace, verdict="go_small", why="Two named buyers.", companies=[{"name": "Acme", "domain": "acme.com"}], scored_at=NOW))
        await session.flush()


async def grant_go(session, event, now: datetime = NOW, *, fit: bool = True):
    """Record a Go on ``event`` straight away (asked and answered by the CEO) and, unless ``fit`` is False, give it a fit summary."""
    if fit:
        await grant_fit(session, event)
    ceo = await ceo_actor(session)
    row = await approvals.request(
        session,
        event,
        ceo,
        kind="qualification",
        amount_cents=None,
        currency=None,
        description=None,
        note=None,
        now=now,
    )
    await approvals.decide(session, row.id, ceo, decision="go", reason="Fits the ICP", now=now)
    return row


async def fit_check_on(session) -> None:
    """Switch the event fit check ON (the events.fit_research slot enabled with an agent): only then does the Qualified gate apply and the CEO alone decide a qualification."""
    slot = await session.get(StudioJobSlotRecord, "events.fit_research")
    if slot is None:
        slot = StudioJobSlotRecord(key="events.fit_research", enabled=False)
        session.add(slot)
    slot.enabled, slot.kind, slot.webhook_sealed = True, "workflow", "sealed-webhook"  # the fit check is a Studio workflow: type Workflow plus its trigger address
    await session.flush()
