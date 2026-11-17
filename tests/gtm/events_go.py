"""Test helpers: the two things an event needs before it can be Qualified: a fit summary and the CEO's recorded decision (a qualification approval answered Go)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select

from gtm.modules.events import approvals
from gtm.modules.events.accounts_models import EventFitRecord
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
    """A fit summary for the event (the earlier event_fit row counts as one until the research table exists)."""
    session.add(EventFitRecord(id=uuid.uuid4(), event_id=event.id, workspace=event.workspace, summary={}, accounts=[]))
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
