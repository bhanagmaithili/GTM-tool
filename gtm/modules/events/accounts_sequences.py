"""Starting a sequence from the event page for one group, in bulk, through the sequence page's own enroll path.

Nothing is sent by this. The sequence must be a reviewed one, so every step waits for the rep's approval; the usual checks (do not contact, a teammate's
recent touch, who may enroll whom) apply to each person, and anyone they stop is listed with the reason.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select, true, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import accounts_service as service
from gtm.modules.events.accounts_models import EventSequenceRecord
from gtm.modules.events.accounts_schemas import EventSequence, SequenceLeftOut, SequenceStarted, SequenceStartIn
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import enroll as sequence_enroll
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.schemas import EnrollIn
from gtm.modules.sequences.service import get as get_sequence
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

CHUNK = 500


async def start(session: AsyncSession, actor: Actor, event_id: uuid.UUID, body: SequenceStartIn, *, own_only: bool = False) -> SequenceStarted:
    await service.event_of(session, event_id)
    sequence = await get_sequence(session, actor, body.sequence_id)
    if not sequence.reviewed:
        raise Unprocessable("Pick a reviewed sequence: from the event page every step waits for the rep's approval before anything is sent.")
    listed = await service.list_accounts(session, event_id, can_edit=True, group=body.group)
    chosen = set(body.account_ids)
    if own_only and not actor.can("manage_event_accounts"):
        # A rep starts people only on accounts they own here as AE or SDR; naming anyone else's (or none) is refused.
        mine = {i.id for i in listed.items if actor.user_id in ((i.ae.id if i.ae else None), (i.sdr.id if i.sdr else None))}
        if not chosen or not chosen <= mine:
            raise Forbidden("You can start sequences only for event accounts you own as AE or SDR.")
    accounts = [i for i in listed.items if i.account_id and (not chosen or i.id in chosen)]
    if not accounts:
        raise Unprocessable("No matched accounts in that group. Companies that aren't tied to an account yet have no people to start.")
    people = (await session.scalars(select(ProspectRecord.id).where(ProspectRecord.company_id.in_([i.account_id for i in accounts])).order_by(ProspectRecord.created_at, ProspectRecord.id))).all() if accounts else []
    if not people:
        raise Unprocessable("None of these accounts has a person to start yet.")
    before = set((await session.scalars(select(EnrollmentRecord.id).where(EnrollmentRecord.sequence_id == sequence.id, EnrollmentRecord.contact_id.in_(list(people))))).all())
    enrolled = queued = 0
    left: list[SequenceLeftOut] = []
    for at in range(0, len(people), CHUNK):
        result = await sequence_enroll.enroll(session, actor, sequence.id, EnrollIn(prospect_ids=list(people[at:at + CHUNK])))
        enrolled, queued = enrolled + result.enrolled, queued + result.queued
        left += [SequenceLeftOut(name=s.name, reason=s.reason or "Not added.") for s in result.skipped]
    # The people just added now say which event they came from, so the event page and the sequence's own People tab can both find them.
    await session.execute(update(EnrollmentRecord).where(EnrollmentRecord.sequence_id == sequence.id, EnrollmentRecord.contact_id.in_(list(people)), EnrollmentRecord.event_id.is_(None), EnrollmentRecord.id.not_in(before) if before else true()).values(event_id=event_id))
    ws = workspace.current(session)
    row = await session.scalar(select(EventSequenceRecord).where(EventSequenceRecord.event_id == event_id, EventSequenceRecord.group_key == body.group, EventSequenceRecord.sequence_id == sequence.id, EventSequenceRecord.workspace == ws))
    if row is None:
        row = EventSequenceRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws, group_key=body.group, sequence_id=sequence.id, people_enrolled=0, people_left_out=0)
        session.add(row)
    row.people_enrolled += enrolled + queued
    row.people_left_out += len(left)
    row.started_by_id, row.started_at = actor.user_id, utc_now_naive()
    await session.commit()
    return SequenceStarted(group=body.group, sequence_id=sequence.id, accounts=len(accounts), people=len(people), enrolled=enrolled, queued=queued, left_out=left)


async def listing(session: AsyncSession, event_id: uuid.UUID) -> list[EventSequence]:
    from gtm.modules.events.accounts_match import user_names

    rows = (await session.execute(
        select(EventSequenceRecord, SequenceRecord.name).join(SequenceRecord, SequenceRecord.id == EventSequenceRecord.sequence_id)
        .where(EventSequenceRecord.event_id == event_id, workspace.mine(EventSequenceRecord.workspace, session)).order_by(EventSequenceRecord.started_at.desc())
    )).all()  # fmt: skip
    names = await user_names(session, {r.started_by_id for r, _ in rows})
    return [EventSequence(id=r.id, group=r.group_key, sequence_id=r.sequence_id, sequence_name=name, people_enrolled=r.people_enrolled, people_left_out=r.people_left_out, started_at=r.started_at,  # type: ignore[arg-type]
                          started_by=PersonRef(id=r.started_by_id, name=names.get(r.started_by_id, "Someone")) if r.started_by_id else None) for r, name in rows]  # fmt: skip

