"""Which sequence each person on a page is in now, how far along, and how it's gone with them in it (spec 37)."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.schemas import ProspectCampaign
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord, StepRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.modules.timeline import campaign as timeline
from gtm.modules.timeline import touches as builder


async def current_for(session: AsyncSession, prospect_ids: list[uuid.UUID]) -> dict[uuid.UUID, ProspectCampaign]:
    if not prospect_ids:
        return {}
    rows = (await session.execute(
        select(EnrollmentRecord, SequenceRecord.name, SequenceRecord.reviewed).join(SequenceRecord, SequenceRecord.id == EnrollmentRecord.sequence_id)
        .where(EnrollmentRecord.contact_id.in_(prospect_ids), EnrollmentRecord.status.in_(OPEN_ENROLLMENT))
    )).all()  # fmt: skip
    if not rows:
        return {}
    versions = {enrollment.version_id for enrollment, _name, _reviewed in rows if enrollment.version_id}
    totals = dict((await session.execute(select(StepRecord.version_id, func.count()).where(StepRecord.version_id.in_(versions)).group_by(StepRecord.version_id))).all()) if versions else {}
    people = list((await session.scalars(select(ProspectRecord).where(ProspectRecord.id.in_([enrollment.contact_id for enrollment, _name, _reviewed in rows])))).all())
    touches = {person.id: row.touches for person, row in await timeline.read(session, people)}
    return {
        enrollment.contact_id: ProspectCampaign(sequence_id=enrollment.sequence_id, sequence_name=name, step=max(enrollment.current_step, 1), of=totals.get(enrollment.version_id, 0), reviewed=bool(reviewed), latest_state=builder.latest_state(touches.get(enrollment.contact_id, []), enrollment.enrolled_at))
        for enrollment, name, reviewed in rows
    }
