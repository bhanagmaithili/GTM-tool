"""The web look as a backup for the AI domain check (R25; Rakesh, 16 Nov 2026: "use it as a backup, not for everything, only when it could not take
the decision").

The first agent (slot ``email.domain_fit``, no tools) answers every pair. Only a pair it answered "unsure" is sent on, once, to a second agent that
may search the web (slot ``email.domain_fit_web``, seeded OFF). Same payload, same answers, same accept rule, same table: the row simply takes the
second answer, with ``source`` saying whether the web was used. A pair the first agent decided is never sent, and neither is one whose run failed
(that one is asked again the next day, as before). With this slot off or not set up, nothing here runs and every answer is the first agent's.

Its own cap, as each pair may cost up to two web searches: 60 pairs an hour, 20 a run. A person's removal still wins, and the first agent being asked
again (after 90 days, or when the account's domains change) starts the pair afresh.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospect_runs import domain_fit
from gtm.modules.prospect_runs.domain_fit_models import AcceptedEmailDomainRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord

SLOT = domain_fit.WEB_SLOT
BATCH = 20
HOURLY_CAP = 60
_d, _a, _p, _e = AcceptedEmailDomainRecord, AccountRecord, ProspectRecord, EnrollmentRecord
_host = func.split_part(func.lower(func.trim(_p.email)), "@", 2)


async def asked_since(session: AsyncSession, since: datetime) -> int:
    return await session.scalar(select(func.count()).select_from(_d).where(_d.web_asked_at >= since)) or 0


async def _unsure(session: AsyncSession, room: int) -> list[AcceptedEmailDomainRecord]:
    """Pairs the first agent called unsure that still matter: someone on that domain is in an open campaign at a live account. Oldest answer first."""
    still = exists(select(_p.id).join(_e, _e.contact_id == _p.id).where(_p.company_id == _d.company_id, _host == _d.domain, _e.status.in_(OPEN_ENROLLMENT)))
    found = (await session.scalars(
        select(_d).join(_a, _a.id == _d.company_id)
        .where(_d.verdict == domain_fit.UNSURE, _d.confidence.is_not(None), _d.removed_at.is_(None), _d.web_asked_at.is_(None), _d.asked_at.is_not(None), _a.deleted_at.is_(None), still)
        .order_by(_d.answered_at, _d.id).limit(room).with_for_update(of=_d, skip_locked=True)
    )).all()  # fmt: skip
    return [row for row in found if domain_fit.wants_web(row)]


async def plan(session: AsyncSession, now: datetime, *, allowed: bool) -> int:
    """One run on the backup agent for the next unsure pairs, while the switch, the first agent and this slot are all on and its cap has room."""
    slot, first = await session.get(StudioJobSlotRecord, SLOT), await session.get(StudioJobSlotRecord, domain_fit.SLOT)
    if not allowed or slot is None or not slot.ready or first is None or not first.ready or not await domain_fit.is_on(session):
        return 0
    room = min(BATCH, HOURLY_CAP - await asked_since(session, now - timedelta(hours=1)))
    rows = await _unsure(session, room) if room > 0 else []
    if not rows:
        return 0
    run_id = uuid.uuid4()
    for row in rows:
        row.asked_at, row.web_asked_at, row.run_id = now, now, run_id
    session.add(StudioRunRecord(
        id=run_id, job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, queued_at=now, counts={"pairs": len(rows)}, skipped=[],
        request={"run_type": domain_fit.RUN_TYPE, "pair_ids": [str(row.id) for row in rows], "backup": domain_fit.WEB},
    ))  # fmt: skip
    await session.commit()
    return len(rows)


async def plan_both(session: AsyncSession, now: datetime, *, allowed: bool) -> int:
    """The tick's one call: the first agent's next pairs, then the backup's."""
    return await domain_fit.plan(session, now, allowed=allowed) + await plan(session, now, allowed=allowed)
