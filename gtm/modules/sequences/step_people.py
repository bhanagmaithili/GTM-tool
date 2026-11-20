"""The names behind each number on a campaign's Results tab (R3.4a, Rakesh 20 Nov 2026): who is done at a step, who is waiting there, who skipped it, who
answered after it, and who is still to come. Read from the same classification as the counts (views.Seen), so a count and its list can't differ."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import views
from gtm.modules.sequences.service import get
from gtm.modules.sequences.vocabulary import ENROLLMENT_STATUSES, STOP_REASONS
from gtm.platform.auth import Actor
from gtm.platform.identity import UserRecord
from gtm.platform.types import UtcDatetime

StepState = Literal["reached", "done", "waiting", "skipped", "replies", "meetings", "bounced", "to_come"]
MOST = 2000


class StepPerson(BaseModel):
    enrollment_id: uuid.UUID
    prospect_id: uuid.UUID
    name: str
    title: str | None
    account: str | None
    rep: str | None = Field(description="Whose campaign it is with them: the rep it sends as.")
    at: UtcDatetime | None = Field(description="When the step was done or skipped, or when it is due. None for someone still to come.")
    campaign: str = Field(description='Where they stand in the campaign now: "In progress", "Paused", "Stopped · Replied".')


class StepPeople(BaseModel):
    number: int
    state: StepState
    total: int = Field(description="The same number the Results tab shows for this step.")
    people: list[StepPerson] = Field(description=f"By name. Up to {MOST}.")


def _standing(enrollment: object) -> str:
    status, reason = getattr(enrollment, "status", ""), STOP_REASONS.get(getattr(enrollment, "stop_reason", None) or "")
    word = ENROLLMENT_STATUSES.get(status, status)
    return f"{word} · {reason}" if reason and status not in ("active", "paused", "queued") else word


async def people_at(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, number: int, state: StepState, abm_tiers: tuple[str, ...] = (), segments: tuple[str, ...] = ()) -> StepPeople:
    sequence = await get(session, actor, sequence_id)
    read = await views.seen_runs(session, views.scoped(sequence.id, abm_tiers, segments))
    by_id = {e.id: e for e in read.enrollments}
    if state == "to_come":
        picked = [(e, None) for e in read.to_come(number)]
    else:
        picked = [(by_id[run.enrollment_id], run.done_at or run.due_at) for run, _mode in read.runs if run.step_number == number and state in read.hits(run) and run.enrollment_id in by_id]
    contact_ids = {e.contact_id for e, _at in picked}
    contacts = {c.id: c for c in (await session.scalars(select(ProspectRecord).where(ProspectRecord.id.in_(contact_ids)))).all()} if contact_ids else {}
    company_ids = {c.company_id for c in contacts.values() if c.company_id}
    accounts = dict((await session.execute(select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_(company_ids)))).all()) if company_ids else {}
    rep_ids = {e.sender_id for e, _at in picked if e.sender_id}
    reps = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(rep_ids)))).all()) if rep_ids else {}
    people = []
    for enrollment, at in picked:
        contact = contacts.get(enrollment.contact_id)
        name = (" ".join(p for p in (contact.first_name, contact.last_name) if p) or contact.email or "Prospect") if contact else "Prospect"
        people.append(StepPerson(
            enrollment_id=enrollment.id, prospect_id=enrollment.contact_id, name=name, title=contact.title if contact else None, account=accounts.get(contact.company_id) if contact else None,
            rep=reps.get(enrollment.sender_id), at=at, campaign=_standing(enrollment),
        ))  # fmt: skip
    people.sort(key=lambda person: (person.name.lower(), str(person.enrollment_id)))
    return StepPeople(number=number, state=state, total=len(people), people=people[:MOST])
