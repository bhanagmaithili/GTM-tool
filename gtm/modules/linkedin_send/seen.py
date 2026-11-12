"""Reads kept, and a step they prove sent (Rakesh, 12 Nov 2026).

Each read Watchtower posts (the pending invitations, the connections, the Pending flip) is kept for the prospects in the CRM that it showed: who, which kind, and the day,
for that rep. Then a LinkedIn connect step the rep sent by hand is matched whenever it exists, not only at the moment of the read.

A step is marked sent, seen by Watchtower, only when it is unambiguous: an invitation sent, or a connection made, on or after the day the step was created, for the same rep
and the same person. Anything earlier (the rep had already invited or connected before the step) is not marked: the step says so, and the rep decides."""
from __future__ import annotations

import uuid
from datetime import date, datetime, time

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.models import LinkedInSeenRecord
from gtm.modules.outreach import fit_hold
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.sequences.models import EnrollmentRecord

INVITE, CONNECTED = "invite", "connected"
SOURCE_OF = {INVITE: "sweep", CONNECTED: "connections"}
_s, _d = LinkedInSeenRecord, OutreachDraftRecord
EARLIER_NOTE = "You already had a {what} with them from {day}, before this step was made. If that is the one, press Mark sent; otherwise send this one."


async def note(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, kind: str, event_on: date | None, source: str, at: datetime) -> None:
    """One row per rep, prospect and kind; the day it happened is the first one read (a later read's 'sent 3 weeks ago' is only approximate)."""
    stmt = insert(_s).values(id=uuid.uuid4(), rep_user_id=rep_id, contact_id=contact_id, kind=kind, event_on=event_on, source=source[:12], first_seen_at=at, last_seen_at=at)
    await session.execute(stmt.on_conflict_do_update(index_elements=["rep_user_id", "contact_id", "kind"], set_={"last_seen_at": at, "event_on": func.coalesce(_s.event_on, stmt.excluded.event_on)}))


async def proof(session: AsyncSession, draft: OutreachDraftRecord, rep_id: uuid.UUID) -> tuple[LinkedInSeenRecord | None, LinkedInSeenRecord | None]:
    """(the read that proves this connect step sent, the earlier one that only shows they were already invited or connected). Either may be None."""
    made = (draft.created_at or datetime.min).date()
    rows = (await session.scalars(select(_s).where(_s.rep_user_id == rep_id, _s.contact_id == draft.contact_id, _s.event_on.is_not(None)).order_by(_s.event_on))).all()
    after = next((row for row in rows if row.event_on >= made), None)
    before = next((row for row in reversed(rows) if row.event_on < made), None)
    return after, before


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
        if after is not None:
            handled.add((rep_id, draft.contact_id))
            at = datetime.combine(after.event_on, time(12)) if after.event_on < now.date() else after.last_seen_at
            if await watching.confirm_draft(session, draft, rep_id, draft.contact_id, "connect", SOURCE_OF[after.kind], at, now):
                done += 1
        elif before is not None and not (draft.send_note or "").startswith("You already had"):
            draft.send_note = EARLIER_NOTE.format(what="pending invitation" if before.kind == INVITE else "connection", day=f"{before.event_on:%d %b}")
    await session.flush()
    return done


def public_not_available(url: str | None, kind: str | None) -> bool:
    """The conversation's address is a member id (or nothing public): the address route can't match it."""
    from gtm.modules.linkedin_send.matcher import public_address

    return public_address(url, kind) is None
