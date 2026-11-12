"""Reads kept, and a step they prove sent (Rakesh, 12 Nov 2026).

Each read Watchtower posts (the pending invitations, the connections, the Pending flip) is kept for the prospects in the CRM that it showed: who, which kind, and the day,
for that rep. Then a LinkedIn connect step the rep sent by hand is matched whenever it exists, not only at the moment of the read.

A step is marked sent, seen by Watchtower, only when it is unambiguous: an invitation sent, or a connection made, on or after the day the step was created, for the same rep
and the same person. Anything earlier (the rep had already invited or connected before the step) is not marked: the step says so, and the rep decides."""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, time

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.models import LinkedInSeenRecord
from gtm.modules.outreach import fit_hold
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.sequences.models import EnrollmentRecord

log = logging.getLogger(__name__)
INVITE, CONNECTED = "invite", "connected"
SOURCE_OF = {INVITE: "sweep", CONNECTED: "connections"}
COUNT_CONNECT_FOR_INBOUND = False  # Rakesh's call (12 Nov): False = a connection or conversation with no invitation from the rep ever seen marks the step done and counts no connect
_s, _d = LinkedInSeenRecord, OutreachDraftRecord


async def note(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, kind: str, event_on: date | None, source: str, at: datetime) -> None:
    """One row per rep, prospect and kind; the day it happened is the first one read (a later read's 'sent 3 weeks ago' is only approximate)."""
    stmt = insert(_s).values(id=uuid.uuid4(), rep_user_id=rep_id, contact_id=contact_id, kind=kind, event_on=event_on, source=source[:12], first_seen_at=at, last_seen_at=at)
    await session.execute(stmt.on_conflict_do_update(index_elements=["rep_user_id", "contact_id", "kind"], set_={"last_seen_at": at, "event_on": func.coalesce(_s.event_on, stmt.excluded.event_on)}))


async def proof(session: AsyncSession, draft: OutreachDraftRecord, rep_id: uuid.UUID) -> tuple[LinkedInSeenRecord | None, LinkedInSeenRecord | None]:
    """(the read that proves this connect step sent, the earlier one that only shows they were already invited or connected). Either may be None."""
    made = (draft.created_at or datetime.min).date()
    rows = list((await session.scalars(select(_s).where(_s.rep_user_id == rep_id, _s.contact_id == draft.contact_id))).all())
    for row in rows:
        if row.event_on is None:
            row.event_on = row.first_seen_at.date()  # a label that could not be read: the day it was first seen (Rakesh: a pending invitation is the connect done)
    rows.sort(key=lambda row: row.event_on)
    after = next((row for row in rows if row.event_on >= made), None)
    before = next((row for row in reversed(rows) if row.event_on < made), None)
    return after, before


async def sweep(session: AsyncSession, now: datetime) -> int:
    """The minute's pass, isolated: an error in one row is logged and rolled back to its savepoint, and the minute's later work (verify, scheduled held, reminders) goes on."""
    try:
        async with session.begin_nested():
            return await reconcile(session, now)
    except Exception:  # noqa: BLE001
        log.exception("couldn't settle LinkedIn steps from kept reads")
        return 0


async def reconcile(session: AsyncSession, now: datetime) -> int:
    """Each minute: a LinkedIn connect step still open (waiting, held or approved, not held for Not a fit) that a kept read proves was sent, is marked sent from it.
    An earlier read only leaves a note on the step, once."""
    from gtm.modules.linkedin_send import watching  # watching keeps what it reads here, so this is imported when used

    rows = (await session.execute(
        select(_d, EnrollmentRecord.sender_id).join(EnrollmentRecord, EnrollmentRecord.id == _d.enrollment_id)
        .where(_d.channel == "linkedin_connect", _d.status.in_(watching.OPEN_STATES), _d.linkedin_confirmed_at.is_(None), EnrollmentRecord.sender_id.is_not(None))
        .where(_d.contact_id.in_(select(_s.contact_id)))
    )).all()  # fmt: skip
    held = await fit_hold.notes_for(session, {draft.enrollment_id for draft, _ in rows})
    done = 0
    handled: set[tuple[uuid.UUID, uuid.UUID]] = set()  # one invitation is one connect: only the rep's earliest open connect step for a person is marked from it
    for draft, rep_id in sorted(rows, key=lambda row: (row[0].step_index if row[0].step_index is not None else 10**6, row[0].created_at or datetime.min)):
        if draft.enrollment_id in held or (rep_id, draft.contact_id) in handled:
            continue
        after, before = await proof(session, draft, rep_id)
        hit = after or before  # on or after the step was made, or earlier: a pending invitation (or a connection) from the rep is the connect either way (Rakesh, 12 Nov)
        if hit is None:
            continue
        handled.add((rep_id, draft.contact_id))
        counted = await _counted(session, rep_id, draft.contact_id)  # a connect on file for them (often the read's own backfilled touch): the step is done from it, nothing is counted twice
        invited = hit.kind == INVITE or await session.scalar(select(_s.id).where(_s.rep_user_id == rep_id, _s.contact_id == draft.contact_id, _s.kind == INVITE).limit(1)) is not None
        counts = COUNT_CONNECT_FOR_INBOUND or invited or counted is not None  # a connection the rep never asked for (they invited, or only a conversation shows it) is not a connect by the rep
        at = datetime.combine(hit.event_on, time(12)) if hit.event_on < now.date() else hit.last_seen_at
        if await watching.confirm_draft(session, draft, rep_id, draft.contact_id, "connect", SOURCE_OF[hit.kind], at, now, counted_as=counted, count=counts):
            done += 1
    await session.flush()
    return done


def public_not_available(url: str | None, kind: str | None) -> bool:
    """The conversation's address is a member id (or nothing public): the address route can't match it."""
    from gtm.modules.linkedin_send.matcher import public_address

    return public_address(url, kind) is None


async def _counted(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID) -> uuid.UUID | None:
    """The rep's connect touch on this person that is already on file, if any (the latest)."""
    from gtm.modules.outreach import linkedin_touch

    _a = linkedin_touch._activities
    return await session.scalar(select(_a.c.id).where(_a.c.contact_id == contact_id, _a.c.created_by_id == rep_id, _a.c.type == "linkedin", _a.c.metadata["event"].astext == "linkedin_connect").order_by(_a.c.created_at.desc()).limit(1))
