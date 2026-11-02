"""Campaigns on the spec's measures (21.9), per sequence, with the old Instantly results beside them. No open or click tracking."""
from __future__ import annotations

import uuid
from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.journey_schemas import Campaigns, DraftsWaiting, OlderCampaign, SequenceRow
from gtm.modules.analytics.journey_tables import drafts, enrollments, inboxes, linkedin_events, sequences, step_runs, touches, users
from gtm.modules.reports.mail import IMPORTED_HISTORY
from gtm.modules.sequences.vocabulary import MANUAL_TASK, OPEN_ENROLLMENT

SENT = ("sent", "done")
CONNECTED = ("connected", "answered", "callback")
OLDER_SHOWN = 10


async def campaigns(session: AsyncSession, *, reps: list[uuid.UUID]) -> Campaigns:
    people = (await session.execute(select(enrollments).where(*([enrollments.c.sender_id.in_(reps)] if reps else [])))).all()
    sequence_of = {row.id: row.sequence_id for row in people}
    by_sequence: dict[uuid.UUID, list] = defaultdict(list)
    for row in people:
        by_sequence[row.sequence_id].append(row)

    sent: Counter[uuid.UUID] = Counter()
    connected: Counter[uuid.UUID] = Counter()
    bounced: Counter[uuid.UUID] = Counter()
    by_hand = 0
    for run in (await session.execute(select(step_runs).where(step_runs.c.enrollment_id.in_(list(sequence_of))))).all() if sequence_of else []:
        sequence = sequence_of[run.enrollment_id]
        by_hand += run.outcome == MANUAL_TASK
        sent[sequence] += run.kind in ("email", "linkedin") and run.status in SENT
        connected[sequence] += run.kind == "call" and (run.outcome or "") in CONNECTED
        bounced[sequence] += run.status == "bounced" or run.bounced_at is not None

    accepted_people = set((await session.scalars(select(linkedin_events.c.contact_id).where(linkedin_events.c.type == "accepted"))).all())
    names = dict((await session.execute(select(sequences.c.id, sequences.c.name))).all())
    rows = [
        SequenceRow(
            name=names.get(sequence, "Unnamed"), active=sum(row.status in OPEN_ENROLLMENT for row in group), sent=sent[sequence],
            replied=sum(row.replied_at is not None for row in group), positive=sum(row.reply_tone == "positive" for row in group),
            meetings=sum(row.stop_reason == "meeting_booked" for row in group), accepted=sum(row.contact_id in accepted_people for row in group),
            connected=connected[sequence], bounced=bounced[sequence],
        )
        for sequence, group in by_sequence.items()
    ]  # fmt: skip

    waiting = (await session.execute(
        select(enrollments.c.sender_id, users.c.name, func.count())
        .select_from(drafts.join(enrollments, enrollments.c.id == drafts.c.enrollment_id).outerjoin(users, users.c.id == enrollments.c.sender_id))
        .where(drafts.c.status == "draft", *([enrollments.c.sender_id.in_(reps)] if reps else [])).group_by(enrollments.c.sender_id, users.c.name)
    )).all()  # fmt: skip

    def event(name: str):
        return func.count().filter(func.jsonb_extract_path_text(touches.c.metadata, "event") == name)

    campaign = func.jsonb_extract_path_text(touches.c.metadata, "campaign_name")
    older = (await session.execute(
        select(campaign.label("name"), event("sent").label("sent"), event("replied").label("replied"), event("bounced").label("bounced"))
        .where(touches.c.external_source == IMPORTED_HISTORY).group_by(campaign).order_by(event("sent").desc()).limit(OLDER_SHOWN)
    )).all()  # fmt: skip
    return Campaigns(
        sequences=sorted((row for row in rows if row.active or row.sent), key=lambda row: (-row.active, row.name)),
        by_rep=sorted((DraftsWaiting(id=rep, name=name or "Unnamed", waiting=n) for rep, name, n in waiting if rep), key=lambda row: (-row.waiting, row.name)),
        inboxes=await session.scalar(select(func.count()).select_from(inboxes)) or 0, manual_linkedin=by_hand,
        older=[OlderCampaign(name=row.name or "Unnamed", sent=row.sent, replied=row.replied, bounced=row.bounced) for row in older],
    )  # fmt: skip
